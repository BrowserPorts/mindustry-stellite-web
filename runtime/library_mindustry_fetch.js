// Bounded-LRU block-streaming WasmFS fetch backend for Mindustry.
//
// Replaces Emscripten's stock libwasmfs_fetch.js (which caches the entire 84.6 MB
// Mindustry.jar permanently in Wasm/JS memory without eviction). Streams large files
// in 256 KiB blocks through a global byte-bounded LRU cache (16 MiB on low-RAM /
// Chromebook devices, 24 MiB on standard devices), using edge-cacheable `?bytes=`
// block URLs with automatic fallback to HTTP 206 Range requests and hard body-size
// caps so an unexpected 200 never buffers a multi-megabyte archive in JS memory.

addToLibrary({
  _wasmfs_create_fetch_backend_js__deps: [
    '$wasmFS$backends',
    '_wasmfs_fetch_get_file_path',
  ],
  _wasmfs_create_fetch_backend_js: async function(backend) {
    var DEFAULT_BLOCK = 262144; // 256 KiB

    function computeBudgetBytes() {
      try {
        if (typeof Module !== 'undefined' && Module['mindustryFetchBudgetBytes'] > 0) {
          return Module['mindustryFetchBudgetBytes'];
        }
        var search = (typeof self !== 'undefined' && self.location && self.location.search) || '';
        var tier = new URLSearchParams(search).get('st_mem');
        if (tier === 'critical' || tier === 'constrained') return 16 * 1024 * 1024;
        var dm = typeof navigator !== 'undefined' ? navigator.deviceMemory : undefined;
        var ua = (typeof navigator !== 'undefined' && navigator.userAgent) || '';
        if ((typeof dm === 'number' && dm <= 4) || /\bCrOS\b/i.test(ua)) {
          return 16 * 1024 * 1024;
        }
      } catch (_e) {}
      return 24 * 1024 * 1024;
    }

    var lru = (typeof globalThis !== 'undefined' && globalThis.__stelliteMindustryFetchLru) || null;
    if (!lru) {
      lru = { budget: computeBudgetBytes(), cache: new Map(), bytes: 0 };
      if (typeof globalThis !== 'undefined') globalThis.__stelliteMindustryFetchLru = lru;
    }
    var files = new Map();
    // null = untested, true = server slices ?bytes=first-last, false = fall back to Range
    var bytesQueryMode = null;

    function normalizeUrl(raw) {
      var cleaned = raw.replace(/([^:])\/{2,}/g, '$1/').replace(/ /g, '%20');
      if (cleaned.indexOf('://') !== -1) return cleaned;
      return new URL(cleaned, self.location.origin).href;
    }

    function blockQueryUrl(baseUrl, first, last) {
      var u = new URL(baseUrl);
      u.searchParams.set('bytes', first + '-' + last);
      return u.href;
    }

    function cancelBody(response) {
      if (response && response.body) {
        response.body.cancel().catch(function() {});
      }
    }

    function hasActiveContentEncoding(response) {
      var ce = (response.headers.get('Content-Encoding') || '').trim().toLowerCase();
      return ce !== '' && ce !== 'identity';
    }

    function parseContentLength(response) {
      var cl = response.headers.get('Content-Length');
      if (!cl) return -1;
      var trimmed = cl.trim();
      if (!/^\d+$/.test(trimmed)) return -1;
      var value = Number(trimmed);
      return Number.isSafeInteger(value) && value >= 0 ? value : -1;
    }

    function parseContentRange(header) {
      if (!header) return null;
      var m = /^bytes\s+(\d+)-(\d+)\/(\d+|\*)$/i.exec(header.trim());
      if (!m) return null;
      var start = Number(m[1]);
      var end = Number(m[2]);
      var total = m[3] === '*' ? -1 : Number(m[3]);
      if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || end < start) return null;
      if (total !== -1 && !Number.isSafeInteger(total)) return null;
      return { start: start, end: end, total: total };
    }

    function parseUnsatisfiedRangeTotal(header) {
      if (!header) return -1;
      var m = /^bytes\s+\*\/(\d+)$/i.exec(header.trim());
      if (!m) return -1;
      var total = Number(m[1]);
      return Number.isSafeInteger(total) && total >= 0 ? total : -1;
    }

    function parseBlockEtag(etag) {
      if (!etag) return null;
      var m = /^(?:W\/)?"([0-9a-z]+)-[0-9a-z]+-([0-9a-z]+)-([0-9a-z]+)"$/i.exec(etag.trim());
      if (!m) return null;
      var total = parseInt(m[1], 36);
      var start = parseInt(m[2], 36);
      var end = parseInt(m[3], 36);
      if (
        !Number.isSafeInteger(total) || total < 0 ||
        !Number.isSafeInteger(start) || start < 0 ||
        !Number.isSafeInteger(end) || end < start
      ) {
        return null;
      }
      return { total: total, start: start, end: end };
    }

    async function readBoundedBody(response, maxBytes) {
      if (!response.body || typeof response.body.getReader !== 'function') {
        var cl = parseContentLength(response);
        if (cl > maxBytes || (cl < 0 && hasActiveContentEncoding(response))) return null;
        var buf = new Uint8Array(await response.arrayBuffer());
        return buf.byteLength <= maxBytes ? buf : null;
      }
      var reader = response.body.getReader();
      var chunks = [];
      var total = 0;
      try {
        while (true) {
          var step = await reader.read();
          if (step.done) break;
          var chunk = step.value;
          if (!chunk || chunk.byteLength === 0) continue;
          total += chunk.byteLength;
          if (total > maxBytes) {
            reader.cancel().catch(function() {});
            return null;
          }
          chunks.push(chunk);
        }
      } catch (err) {
        reader.cancel().catch(function() {});
        throw err;
      }
      if (chunks.length === 0) return new Uint8Array(0);
      if (chunks.length === 1) return chunks[0];
      var out = new Uint8Array(total);
      var offset = 0;
      for (var i = 0; i < chunks.length; i++) {
        out.set(chunks[i], offset);
        offset += chunks[i].byteLength;
      }
      return out;
    }

    function getFileEntry(file) {
      var info = files.get(file);
      if (!info) {
        var rawUrl = UTF8ToString(__wasmfs_fetch_get_file_path(file));
        info = {
          url: normalizeUrl(rawUrl),
          chunkSize: DEFAULT_BLOCK,
          sizePromise: null,
          knownSize: -1,
          wholeFile: null,
        };
        files.set(file, info);
      }
      return info;
    }

    function evictToBudget() {
      while (lru.bytes > lru.budget && lru.cache.size > 1) {
        var oldestKey = lru.cache.keys().next().value;
        var oldest = lru.cache.get(oldestKey);
        lru.cache.delete(oldestKey);
        if (oldest && oldest.size) {
          lru.bytes = Math.max(0, lru.bytes - oldest.size);
        }
      }
    }

    function dropFileFromCache(file) {
      var prefix = backend + ':' + file + ':';
      for (var entry of lru.cache) {
        if (entry[0].startsWith(prefix)) {
          lru.cache.delete(entry[0]);
          if (entry[1] && entry[1].size) {
            lru.bytes = Math.max(0, lru.bytes - entry[1].size);
          }
        }
      }
      files.delete(file);
    }

    async function fetchWithRetry(url, range, isBlockQuery) {
      var lastErr = null;
      for (var attempt = 0; attempt < 5; attempt++) {
        if (attempt) {
          await new Promise(function(resolve) { setTimeout(resolve, 100 * (1 << (attempt - 1))); });
        }
        try {
          var init = range ? { headers: { 'Range': 'bytes=' + range } } : undefined;
          var response = await fetch(url, init);
          if (
            response.status === 206 ||
            response.status === 200 ||
            response.status === 404 ||
            response.status === 416 ||
            (isBlockQuery && response.status >= 400 && response.status < 500 &&
              response.status !== 408 && response.status !== 429)
          ) {
            return response;
          }
          cancelBody(response);
          lastErr = new Error('HTTP ' + response.status + ' for ' + url);
        } catch (err) {
          lastErr = err;
        }
      }
      throw lastErr || new Error('Fetch failed for ' + url);
    }

    function getSize(info) {
      if (info.knownSize >= 0) return Promise.resolve(info.knownSize);
      if (!info.sizePromise) {
        info.sizePromise = (async function() {
          var maxWhole = info.chunkSize * 2;
          // Probe ?bytes=0-0 first so edge-cached 1-byte block responses carry the total
          // size in ETag without triggering a cold-edge full-file fill or a 1 MiB sealed
          // range read. Fall back to Range: bytes=0-0 when ETag is absent or sealed.
          if (bytesQueryMode !== false) {
            var probe = await fetchWithRetry(blockQueryUrl(info.url, 0, 0), null, true);
            if (probe.status === 404) {
              cancelBody(probe);
              return -{{{ cDefs.ENOENT }}};
            }
            if (probe.status === 416) {
              var probeTotal = parseUnsatisfiedRangeTotal(probe.headers.get('Content-Range'));
              cancelBody(probe);
              if (probeTotal === 0) {
                info.knownSize = 0;
                info.wholeFile = new Uint8Array(0);
                return 0;
              }
            } else if (probe.status === 200) {
              var probeEncoded = hasActiveContentEncoding(probe);
              var probeCl = parseContentLength(probe);
              if (!probeEncoded && probeCl > maxWhole) {
                cancelBody(probe);
                bytesQueryMode = false;
                info.knownSize = probeCl;
                return probeCl;
              }
              var etagInfo = parseBlockEtag(probe.headers.get('ETag'));
              if (etagInfo && etagInfo.start === 0 && etagInfo.end === 0) {
                var probeByte = await readBoundedBody(probe, 1024);
                if (probeByte !== null && probeByte.byteLength === 1) {
                  if (etagInfo.total > 1) bytesQueryMode = true;
                  info.knownSize = etagInfo.total;
                  return etagInfo.total;
                }
              } else {
                var probeData = await readBoundedBody(probe, maxWhole);
                if (probeData === null) {
                  bytesQueryMode = false;
                } else if (probeData.byteLength === 0) {
                  info.knownSize = 0;
                  info.wholeFile = probeData;
                  return 0;
                } else if (probeData.byteLength > 1) {
                  bytesQueryMode = false;
                  info.knownSize = probeData.byteLength;
                  info.wholeFile = probeData;
                  return info.knownSize;
                }
              }
            } else {
              cancelBody(probe);
              bytesQueryMode = false;
            }
          }

          var response = await fetchWithRetry(info.url, '0-0', false);
          if (response.status === 404) {
            cancelBody(response);
            return -{{{ cDefs.ENOENT }}};
          }
          if (response.status === 416) {
            var emptyTotal = parseUnsatisfiedRangeTotal(response.headers.get('Content-Range'));
            cancelBody(response);
            if (emptyTotal === 0) {
              info.knownSize = 0;
              info.wholeFile = new Uint8Array(0);
              return 0;
            }
            throw new Error('Range probe 416 for ' + info.url);
          }
          if (response.status === 206) {
            var cr = parseContentRange(response.headers.get('Content-Range'));
            await readBoundedBody(response, 1024);
            if (cr && cr.total >= 0) {
              info.knownSize = cr.total;
              return info.knownSize;
            }
          }
          if (response.status === 200) {
            var encoded = hasActiveContentEncoding(response);
            var cl = parseContentLength(response);
            if (!encoded && cl > maxWhole) {
              cancelBody(response);
              info.knownSize = cl;
              return cl;
            }
            var data = await readBoundedBody(response, maxWhole);
            if (data !== null) {
              info.knownSize = data.byteLength;
              info.wholeFile = data;
              return info.knownSize;
            }
          }
          throw new Error('Cannot determine size for ' + info.url);
        })();
        info.sizePromise.catch(function() { info.sizePromise = null; });
      }
      return info.sizePromise;
    }

    async function fetchBlockBytes(info, first, last, total) {
      var expected = last - first + 1;
      var maxWhole = info.chunkSize * 2;

      if (bytesQueryMode !== false) {
        var blockResp = await fetchWithRetry(blockQueryUrl(info.url, first, last), null, true);
        if (blockResp.status === 404) {
          cancelBody(blockResp);
          throw { status: 404 };
        }
        if (blockResp.status === 416) {
          cancelBody(blockResp);
          throw new Error('HTTP 416 for ' + info.url);
        }
        if (blockResp.status === 200) {
          var blockEtag = parseBlockEtag(blockResp.headers.get('ETag'));
          if (blockEtag && (blockEtag.start !== first || blockEtag.end !== last || blockEtag.total !== total)) {
            cancelBody(blockResp);
            throw new Error('Block ETag mismatch for ' + info.url);
          }
          var blockCl = parseContentLength(blockResp);
          if (!hasActiveContentEncoding(blockResp) && blockCl > expected) {
            cancelBody(blockResp);
            bytesQueryMode = false;
          } else {
            var blockData = await readBoundedBody(blockResp, expected);
            if (blockData === null) {
              bytesQueryMode = false;
            } else if (blockData.byteLength === expected) {
              if (total > expected) bytesQueryMode = true;
              return blockData;
            } else {
              throw new Error('Short block (' + blockData.byteLength + ' != ' + expected + ') for ' + info.url);
            }
          }
        } else {
          cancelBody(blockResp);
          bytesQueryMode = false;
        }
      }

      var response = await fetchWithRetry(info.url, first + '-' + last, false);
      if (response.status === 404) {
        cancelBody(response);
        throw { status: 404 };
      }
      if (response.status === 416) {
        cancelBody(response);
        throw new Error('HTTP 416 for ' + info.url);
      }
      if (response.status === 206) {
        var cr = parseContentRange(response.headers.get('Content-Range'));
        if (!cr || cr.start !== first || (cr.total >= 0 && cr.total !== total)) {
          cancelBody(response);
          throw new Error('Unexpected Content-Range for ' + info.url + ': ' + (response.headers.get('Content-Range') || 'missing'));
        }
        var bytes = await readBoundedBody(response, expected);
        if (!bytes || bytes.byteLength !== expected) {
          throw new Error('Short 206 block for ' + info.url);
        }
        return bytes;
      }
      if (response.status === 200) {
        var cl = parseContentLength(response);
        if (total > maxWhole || cl > maxWhole) {
          cancelBody(response);
          throw new Error('Refusing unbounded 200 for ' + info.url);
        }
        var full = await readBoundedBody(response, maxWhole);
        if (!full || full.byteLength < last + 1) {
          throw new Error('Invalid 200 fallback body for ' + info.url);
        }
        return full.subarray(first, last + 1).slice();
      }
      cancelBody(response);
      throw new Error('Unexpected HTTP ' + response.status + ' for ' + info.url);
    }

    function getBlock(file, info, index, total) {
      var key = backend + ':' + file + ':' + index;
      var existing = lru.cache.get(key);
      if (existing) {
        lru.cache.delete(key);
        lru.cache.set(key, existing);
        return existing.promise;
      }
      var blockSize = info.chunkSize;
      var first = index * blockSize;
      var last = Math.min(total, first + blockSize) - 1;
      var expected = last - first + 1;
      var slot = { size: expected, promise: null };
      slot.promise = fetchBlockBytes(info, first, last, total);
      slot.promise.catch(function() {
        if (lru.cache.get(key) === slot) {
          lru.cache.delete(key);
          lru.bytes = Math.max(0, lru.bytes - slot.size);
        }
      });
      lru.cache.set(key, slot);
      lru.bytes += expected;
      evictToBudget();
      return slot.promise;
    }

    wasmFS$backends[backend] = {
      allocFile: async function(_file) {},
      freeFile: async function(file) {
        dropFileFromCache(file);
      },
      write: async function(_file, _buffer, _length, _offset) {
        return -{{{ cDefs.EROFS }}};
      },
      read: async function(file, buffer, length, offset) {
        if (offset < 0 || length <= 0) return 0;
        try {
          var info = getFileEntry(file);
          var total = await getSize(info);
          if (total < 0) return total;
          if (offset >= total) return 0;
          var end = Math.min(total, offset + length);
          if (info.wholeFile) {
            var slice = info.wholeFile.subarray(offset, end);
            HEAPU8.set(slice, buffer);
            return slice.length;
          }
          var blockSize = info.chunkSize;
          var done = 0;
          for (var at = offset; at < end;) {
            var idx = Math.floor(at / blockSize);
            var bytes = await getBlock(file, info, idx, total);
            var from = at - idx * blockSize;
            var avail = bytes.length - from;
            if (avail <= 0) break;
            var count = Math.min(avail, end - at);
            HEAPU8.set(bytes.subarray(from, from + count), buffer + done);
            done += count;
            at += count;
          }
          return done;
        } catch (err) {
          if (err && err.status === 404) return -{{{ cDefs.ENOENT }}};
          return -{{{ cDefs.EIO }}};
        }
      },
      getSize: async function(file) {
        try {
          var info = getFileEntry(file);
          var total = await getSize(info);
          return total < 0 ? 0 : total;
        } catch (_err) {
          return 0;
        }
      },
    };
  },
});

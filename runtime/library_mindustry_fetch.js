// Bounded-LRU HTTP 206 Range WasmFS fetch backend for Mindustry.
//
// Replaces Emscripten's stock libwasmfs_fetch.js (which caches the entire 84.6 MB
// Mindustry.jar permanently in Wasm/JS memory without eviction). Streams large files
// in 256 KiB HTTP 206 Range blocks through a global byte-bounded LRU cache
// (16 MiB on low-RAM / Chromebook devices, 24 MiB on standard devices).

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

    function normalizeUrl(raw) {
      var cleaned = raw.replace(/([^:])\/{2,}/g, '$1/').replace(/ /g, '%20');
      if (cleaned.indexOf('://') !== -1) return cleaned;
      return new URL(cleaned, self.location.origin).href;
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

    async function fetchWithRetry(url, range) {
      var lastErr = null;
      for (var attempt = 0; attempt < 5; attempt++) {
        if (attempt) {
          await new Promise(function(resolve) { setTimeout(resolve, 250 * attempt * attempt); });
        }
        try {
          var init = range ? { headers: { 'Range': 'bytes=' + range } } : undefined;
          var response = await fetch(url, init);
          if (response.status === 206 || response.status === 200 || response.status === 404) {
            return response;
          }
          if (response.body) response.body.cancel().catch(function() {});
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
          var response = await fetchWithRetry(info.url, '0-0');
          if (response.status === 404) return -{{{ cDefs.ENOENT }}};
          if (response.status === 206) {
            var cr = response.headers.get('Content-Range') || '';
            var match = /\/(\d+)$/.exec(cr);
            await response.arrayBuffer();
            if (match) {
              info.knownSize = Number(match[1]);
              return info.knownSize;
            }
          }
          if (response.status === 200) {
            var cl = response.headers.get('Content-Length');
            var total = cl ? Number(cl) : NaN;
            if (Number.isFinite(total) && total > info.chunkSize * 2) {
              if (response.body) response.body.cancel().catch(function() {});
              info.knownSize = total;
              return total;
            }
            var data = new Uint8Array(await response.arrayBuffer());
            info.knownSize = data.byteLength;
            if (data.byteLength <= info.chunkSize) {
              info.wholeFile = data;
            }
            return info.knownSize;
          }
          throw new Error('Cannot determine size for ' + info.url);
        })();
        info.sizePromise.catch(function() { info.sizePromise = null; });
      }
      return info.sizePromise;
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
      slot.promise = fetchWithRetry(info.url, first + '-' + last).then(async function(response) {
        if (response.status === 404) throw { status: 404 };
        if (response.status === 206) return new Uint8Array(await response.arrayBuffer());
        var full = new Uint8Array(await response.arrayBuffer());
        return full.subarray(first, Math.min(full.length, last + 1)).slice();
      });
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

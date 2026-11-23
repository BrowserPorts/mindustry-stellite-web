package arc.backend.sdl;

/** Maps SDL finger IDs to the stable pointer slots expected by Arc gestures. */
final class TouchPointers {
    private static final int slots = 20;

    final int[] x = new int[slots], y = new int[slots];
    final int[] dx = new int[slots], dy = new int[slots];
    final boolean[] active = new boolean[slots];
    private final boolean[] tracked = new boolean[slots];
    private final long[] ids = new long[slots];
    int count;

    int update(long id, int action, int nextX, int nextY) {
        int slot = find(id);
        if (action == 0) {
            if (slot >= 0) return -1;
            slot = freeSlot();
            if (slot < 0) return -1;
            tracked[slot] = active[slot] = true;
            ids[slot] = id;
            x[slot] = nextX;
            y[slot] = nextY;
            count++;
            return slot;
        }
        if (slot < 0) return -1;
        dx[slot] += nextX - x[slot];
        dy[slot] += nextY - y[slot];
        x[slot] = nextX;
        y[slot] = nextY;
        if (action == 2) {
            active[slot] = false;
            count--;
        }
        return slot;
    }

    boolean owns(int slot) {
        return slot >= 0 && slot < slots && tracked[slot];
    }

    void endFrame() {
        for (int slot = 0; slot < slots; slot++) {
            dx[slot] = dy[slot] = 0;
            tracked[slot] = active[slot];
        }
    }

    private int find(long id) {
        for (int slot = 0; slot < slots; slot++) {
            if (active[slot] && ids[slot] == id) return slot;
        }
        return -1;
    }

    private int freeSlot() {
        for (int slot = 0; slot < slots; slot++) {
            if (!tracked[slot]) return slot;
        }
        return -1;
    }
}

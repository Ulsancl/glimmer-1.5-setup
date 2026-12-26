"""CPU reference models for the optional Glimmer decoder experiments. No inference."""
from array import array
from collections import deque
import math


class DraftPolicy:
    """Compare observed cost per emitted token against non-draft latency, in ms."""
    def __init__(self, baseline_ms):
        if not math.isfinite(baseline_ms) or baseline_ms <= 0:
            raise ValueError('초안 없는 기준 시간을 확인하세요.')
        self.baseline = baseline_ms
        self.window = deque(maxlen=4)
        self.pause = 0

    def next_depth(self, maximum=15):
        if not 0 <= maximum <= 15:
            raise ValueError('초안 상한을 확인하세요.')
        if self.pause:
            self.pause -= 1
            return 0
        if not self.window:
            return min(7, maximum)
        avg = sum(a for a, _, _ in self.window) / len(self.window)
        return min(maximum, 4 if avg < 2 else 7 if avg < 5 else 15)

    def observe(self, proposed, accepted, emitted, draft_ms, verify_ms):
        if (not 0 <= accepted <= proposed <= 15 or not 1 <= emitted <= proposed + 1
                or not all(math.isfinite(t) and t >= 0 for t in (draft_ms, verify_ms))):
            raise ValueError('잘못된 초안 통계입니다.')
        if not proposed:
            return
        self.window.append((accepted, emitted, draft_ms + verify_ms))
        if len(self.window) == self.window.maxlen:
            elapsed = sum(ms for _, _, ms in self.window)
            if elapsed >= self.baseline * sum(n for _, n, _ in self.window):
                self.window.clear()
                self.pause = 4


class CopyIndex:
    """Recent linked occurrences. Negative IDs mark special tokens or embedding overrides."""
    def __init__(self):
        self.ids = array('i')
        self.prev = array('i')
        self.head = array('i', [-1]) * 200000

    def append(self, token, tagged=False):
        if len(self.ids) >= 1048576:
            raise ValueError('문맥 한도 초과')
        key = token if not tagged and 0 <= token < 200000 else -1
        self.ids.append(key)
        self.prev.append(self.head[key] if key >= 0 else -1)
        if key >= 0:
            self.head[key] = len(self.ids) - 1

    def truncate(self, length):
        if not 0 <= length <= len(self.ids):
            raise ValueError('범위를 벗어난 복원 지점')
        while len(self.ids) > length:
            key, previous = self.ids.pop(), self.prev.pop()
            if key >= 0:
                self.head[key] = previous

    def proposal(self, anchor, maximum=15, *, indexed=True):
        n = len(self.ids)
        if not 0 <= anchor < 200000 or n < 27 or maximum < 4:
            return []
        stop = n - 11
        best, result = 0, []
        pos = self.head[anchor] if indexed else stop - 5
        while pos >= 11:
            j = pos + 1
            pos = self.prev[pos] if indexed else pos - 1
            if j > stop - 4 or self.ids[j - 1] != anchor:
                continue
            k = 1
            while k < min(64, j, n - j):
                if self.ids[n - k] < 0 or self.ids[n - k] != self.ids[j - 1 - k]:
                    break
                k += 1
            if k < 12 or k <= best:
                continue
            tail = []
            for i in range(j, min(stop, j + min(maximum, 15))):
                if self.ids[i] < 0:
                    break
                tail.append(self.ids[i])
            if len(tail) >= 4:
                best, result = k, tail
                if k == 64:
                    break
        return result


class LocalWindow:
    """Absolute positions for 39 sliding layers only. Never wrap the 13 global layers."""
    span = 65536
    horizon = 2048

    def __init__(self):
        self.length = self.oldest = 0

    def append(self, count):
        if not 1 <= count <= 64 or self.length + count > 1048576:
            raise ValueError('잘못된 KV 추가 범위')
        start = self.length
        self.length += count
        self.oldest = max(self.oldest, self.length - self.span)
        return [i % self.span for i in range(start, self.length)]

    def truncate(self, length):
        if not 0 <= length <= self.length:
            raise ValueError('범위를 벗어난 복원 지점')
        if length and self.oldest > max(0, length - self.horizon + 1):
            return False  # Re-read from the original prompt, never use overwritten rows.
        self.length = length
        if not length:
            self.oldest = 0
        return True

"""Pure quota/block policy. Counts include completed primary and unexpired slots."""
import secrets

def choose_group(remaining, available, rng=None):
    if not isinstance(remaining, str) or len(remaining)>8 or any(g not in 'AB' for g in remaining):
        raise ValueError('Invalid allocation queue')
    free = [g for g in 'AB' if available[g] > 0]
    if not free: return None, remaining, None
    if len(free)==1:
        # Preserve the queue; forced allocation is explicitly recorded.
        return free[0], remaining, 'quota_forced'
    rng = rng or secrets.SystemRandom()
    if not remaining:
        size = rng.choice([4,6,8]); block = list('A'*(size//2)+'B'*(size//2)); rng.shuffle(block)
        remaining = ''.join(block)
    return remaining[0], remaining[1:], 'block'

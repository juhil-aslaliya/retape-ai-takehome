import math

def get_best_sequence(k, T, F, S, is_balloon):
    # F[i] is the minimum allowed value for payment i (0-indexed)
    # T is the total amount to sum to
    # S is max segments
    
    if is_balloon:
        # For balloon, we just use the minimums and put the rest in the last payment
        seq = []
        prev = 0
        for i in range(k):
            val = max(F[i], prev)
            seq.append(val)
            prev = val
        if sum(seq) > T:
            return None
        rem = T - sum(seq)
        seq[-1] += rem
        return seq
        
    # For staircase, generate partitions
    def generate_partitions(n, parts):
        if parts == 1:
            yield [n]
            return
        for i in range(1, n - parts + 2):
            for rest in generate_partitions(n - i, parts - 1):
                yield [i] + rest
                
    best_seq = None
    
    for s in range(1, S + 1):
        for partition in generate_partitions(k, s):
            # gcd check
            g = partition[0]
            for p in partition[1:]:
                g = math.gcd(g, p)
            if T % g != 0:
                continue
                
            # compute F_prime
            F_prime = []
            idx = 0
            for L in partition:
                max_f = 0
                for i in range(idx, idx + L):
                    max_f = max(max_f, F[i])
                F_prime.append(max_f)
                idx += L
                
            # F_prime needs to be strictly increasing
            for i in range(1, s):
                F_prime[i] = max(F_prime[i], F_prime[i-1] + 1)
                
            def search(seg_idx, current_sum, prev_v):
                if seg_idx == s - 1:
                    rem = T - current_sum
                    if rem % partition[seg_idx] == 0:
                        v_s = rem // partition[seg_idx]
                        if v_s >= F_prime[seg_idx] and v_s > prev_v:
                            yield [v_s]
                    return
                L = partition[seg_idx]
                min_v = max(F_prime[seg_idx], prev_v + 1)
                
                # To prevent deep recursion/loops, calculate max possible v
                # min sum for the rest is sum_{i > seg_idx} partition[i] * F_prime[i]
                min_rest = sum(partition[i] * max(F_prime[i], min_v + (i - seg_idx)) for i in range(seg_idx + 1, s))
                max_v = (T - current_sum - min_rest) // L
                
                for v in range(min_v, max_v + 1):
                    for tail in search(seg_idx + 1, current_sum + L * v, v):
                        yield [v] + tail
                        return
                        
            for vals in search(0, 0, -1):
                seq = []
                for L, v in zip(partition, vals):
                    seq.extend([v] * L)
                if best_seq is None or seq < best_seq:
                    best_seq = seq
                    
    return best_seq

print(get_best_sequence(3, 100, [25, 25, 25], 2, False))
print(get_best_sequence(6, 1000, [50, 50, 50, 50, 50, 50], 3, False))

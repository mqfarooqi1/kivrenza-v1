"""Reusable exact rank index reused across statistical measures.

Cumulative frequencies avoid expanding repeated observations or virtual
insertions. Construction takes ordered (value, count) pairs; evaluation
uses the same inclusive linear interpolation as the original engine.
"""
from bisect import bisect_right
from collections import Counter
from fractions import Fraction

from kvz_performance import observe_rank_index
from kvz_budget import charge


class RankIndex:
    __slots__ = ("data", "ends")

    def __init__(self, ordered):
        # Internal callers supply sorted, unique values and positive counts.
        # Copy both arrays; mutation of the caller's frequency map cannot
        # affect an already constructed curve or another evaluation.
        data, ends, total = [], [], 0
        for value, count in ordered:
            data.append(value)
            total += count
            ends.append(total)
        self.data, self.ends = tuple(data), tuple(ends)
        observe_rank_index(len(self.data), self.ends[-1] if self.ends else 0)

    @classmethod
    def from_sample(cls, sample):
        freq = sample if isinstance(sample, Counter) else Counter(sample)
        charge("distribution_entries", len(freq))
        return cls(sorted(freq.items()))

    def curve(self, q, value):
        """Evaluate q*(n+k-1)/100 after inserting k identical values."""
        data, ends = self.data, self.ends
        cut = bisect_right(data,value)
        pos = ends[cut-1] if cut else 0
        n = ends[-1]

        def evaluate(k):
            def at(i):
                if i < pos:
                    return data[bisect_right(ends,i)]
                return value if i < pos+k else data[bisect_right(ends,i-k)]

            rank,rem = divmod(q*(n+k-1),100)
            x = at(rank)
            if not rem:
                return x
            return x+Fraction(rem,100)*(at(rank+1)-x)
        return evaluate

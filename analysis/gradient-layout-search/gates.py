"""Exact rate-limit arithmetic for matched call populations."""
from numbers import Integral


def within_weak_margin(candidate_count,reference_count,calls):
    if not all(isinstance(x,Integral) for x in [candidate_count,reference_count,calls]):
        raise TypeError('Call counts must be integers')
    if calls<=0 or min(candidate_count,reference_count)<0 or max(candidate_count,reference_count)>calls:
        raise ValueError('Invalid call counts')
    # 0.5 percentage points is exactly 1/200, including the boundary.
    return 200*(candidate_count-reference_count)<=calls

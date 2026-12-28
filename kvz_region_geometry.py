"""Exact geometry for relatively open rational cells in the unit square."""
from fractions import Fraction as F
from math import gcd,lcm
from functools import reduce
import re

from kvz_integer_verify import require
from kvz_sensitivity_verify import exact_text,MAX_ENDPOINT_CHARS

ZERO,ONE=F(0),F(1)
MAX_VERTICES=128
CORNERS=((ZERO,ZERO),(ONE,ZERO),(ONE,ONE),(ZERO,ONE))


def value(line,p):return line[0]+line[1]*p[0]+line[2]*p[1]


def sub(a,b):return tuple(x-y for x,y in zip(a,b))


def neg(a):return tuple(-x for x in a)


def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def hull(points):
    """Unique CCW convex hull with collinear intermediate vertices removed."""
    ps=sorted(set(points))
    if len(ps)<=2:return tuple(ps)
    def half(seq):
        out=[]
        for p in seq:
            while len(out)>=2 and cross(out[-2],out[-1],p)<=0:out.pop()
            out.append(p)
        return out
    h=tuple(half(ps)[:-1]+half(reversed(ps))[:-1])
    require(len(h)<=MAX_VERTICES,"region_vertex_limit")
    return h


def dimension(cell):return 0 if len(cell)==1 else 1 if len(cell)==2 else 2


def roots():
    """Disjoint relative interiors covering the closed unit square."""
    return [(p,) for p in CORNERS]+[hull((a,b)) for a,b in zip(CORNERS,CORNERS[1:]+CORNERS[:1])]+[hull(CORNERS)]


def center(cell):
    return tuple(sum((p[i] for p in cell),ZERO)/len(cell) for i in (0,1))


def member(cell,p):
    if len(cell)==1:return p==cell[0]
    if len(cell)==2:
        a,b=cell
        return cross(a,b,p)==0 and a<p<b
    return all(cross(a,b,p)>0 for a,b in zip(cell,cell[1:]+cell[:1]))


def clip(cell,line):
    """Closed hull intersection with one nonstrict affine halfspace."""
    if not cell:return ()
    vs=[value(line,p) for p in cell]
    if min(vs)>=0:return cell
    if max(vs)<0:return ()
    out=[p for p,w in zip(cell,vs) if w>=0]
    if len(cell)>1:
        for i,a in enumerate(cell):
            j=(i+1)%len(cell);b=cell[j];u,v=vs[i],vs[j]
            if u*v<0:
                t=u/(u-v)
                out.append(tuple(x+t*(y-x) for x,y in zip(a,b)))
    return hull(out)


def crosses(cell,line):
    vs=[value(line,p) for p in cell]
    return min(vs)<0<max(vs)


def split(cell,line):
    require(crosses(cell,line),"region_nonprogress_split")
    low=clip(cell,neg(line));high=clip(cell,line);equal=clip(high,neg(line))
    require(low and high and equal and dimension(low)==dimension(cell)==dimension(high)
            and dimension(equal)==dimension(cell)-1,"region_split_invariant")
    return low,equal,high


def satisfied(inequality,p):
    line,strict=inequality;v=value(line,p)
    return v>0 if strict else v>=0


def possible(cell,inequalities,meter):
    """Exists a point in relint(cell) satisfying all >= or > constraints.

    Clip the closure with every nonstrict inequality. Its vertex mean is
    in its relative interior. A strict form or original face boundary
    can exclude that mean only if it excludes the entire clipped region.
    """
    closure=cell
    strict=[]
    for line,is_strict in inequalities:
        meter.charge()
        if is_strict:strict.append(line)
        closure=clip(closure,line)
        if not closure:return False
    p=center(closure)
    return member(cell,p) and all(value(line,p)>0 for line in strict)


def primitive(line):
    """Canonical primitive integer form for a splitting hyperplane."""
    den=lcm(*(x.denominator for x in line));nums=[int(x*den) for x in line]
    g=reduce(gcd,nums,0);require(g!=0,"region_zero_line")
    nums=[x//g for x in nums]
    if next(x for x in nums if x)<0:nums=[-x for x in nums]
    return tuple(F(x) for x in nums)


def line_text(line):return [exact_text(x) for x in primitive(line)]


def parse_line(raw):
    require(isinstance(raw,list) and len(raw)==3 and all(isinstance(s,str) and 0<len(s)<=MAX_ENDPOINT_CHARS
            and re.fullmatch(r"-?(?:0|[1-9][0-9]*)",s) for s in raw),"invalid_region_line")
    line=tuple(F(s) for s in raw)
    require(line_text(line)==raw and (line[1] or line[2]),"invalid_region_line")
    return line


def vertices(cell):return [[exact_text(t) for t in p] for p in cell]

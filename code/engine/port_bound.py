from channel import *

def port_formula(rows,left_exits,right,ordered,density_cuts=False,details=None,pool=None):
    w=len(rows[0]);p=pool if pool is not None else IDPool();cnf=CNF()
    def either(ls):
        f=p.id()
        for a in ls:cnf.append([-a,f])
        cnf.append([-f]+list(ls));return f
    def both(a,b):
        f=p.id();cnf.extend([[-f,a],[-f,b],[-a,-b,f]]);return f
    loci=defaultdict(list)
    for x,pair in enumerate(zip(*rows)):
        for n in sorted(set(pair)-{0}):loci[n].append(x)
    for n in left_exits:loci[n].insert(0,-1)
    for n in right:loci[n].append(w)
    cost=[];bits={};active=defaultdict(dict);touch={};base=0
    for n,xs in sorted(loci.items()):
        if min(xs)==max(xs):continue
        base+=sum(0<=i<w for i in xs)
        extra,omit=p.id(),p.id();cost.extend([extra,omit]);cnf.append([-omit,extra])
        if details is not None:details[n]=(extra,omit)
        if sum(a.count(n) for a in rows)+left_exits.count(n)+right.count(n)==2:cnf.append([-extra,omit])
        forks=[];port=[[],[]]
        for x in xs:
            a,b=p.id(),p.id();port[0].append(a);port[1].append(b)
            cnf.extend([[a,b,omit],[-b,extra],[-a,-omit],[-b,-omit]])
            touch[n,x]=[a,b]
            if 0<=x<w:forks.append(both(a,b))
        cnf.append([-extra,omit]+forks)
        for j in (0,1):
            key=n,j
            bits[key]=[p.id() for _ in range(18)]
            for a,b in zip(bits[key],bits[key][1:]):cnf.append([-b,a])
            left=[either(port[j][:i+1]) for i in range(len(xs))]
            rightside=[either(port[j][i:]) for i in range(len(xs))]
            for i,x in enumerate(xs):
                active[max(0,min(x,w-1))][key]=both(left[i],rightside[i])
                if i+1<len(xs):
                    live=both(left[i],rightside[i+1])
                    for xx in range(x+1,min(xs[i+1],w)):active[xx][key]=live
    # When x=w represents an exit at w-1, its ownership and ordering are mandatory.
    # At w-1 an interior pin of the same net can coexist with this exit; combining
    # the two active flags would strengthen the relaxation. Keeping the exit suffices.
    order={}
    def less(a,b):
        if (a,b) not in order:
            f=order[a,b]=p.id();aa=bits[a];bb=bits[b]
            cnf.extend([[-f,bb[0]],[-f,-aa[-1]]])
            for x,y in zip(aa,bb[1:]):cnf.append([-f,-x,y])
        return order[a,b]
    seen=set()
    for x in range(w):
        for (a,u),(b,v) in combinations(sorted(active[x].items()),2):
            if a[0]==b[0] or (u,v) in seen:continue
            seen.add((u,v));cnf.append([-u,-v,less(a,b),less(b,a)])
    def above(a,x,b,y):
        if (a,x) not in touch or (b,y) not in touch:return
        for i,f in enumerate(touch[a,x]):
            for j,g in enumerate(touch[b,y]):cnf.append([-f,-g,less((a,i),(b,j))])
    for x,(a,b) in enumerate(zip(*rows)):
        if a!=b:above(a,x,b,x)
    for a,b in combinations(right if ordered else [],2):above(a,w,b,w)
    if density_cuts:
        # Every globally spanning net occupies at least one H vertex in each
        # column of its closed span, including omitted nets. Two intersecting
        # distinct horizontal components consume one additional vertex.
        for x in range(w):
            nets=[n for n,xs in loci.items() if len(xs)>1 and max(0,min(xs))<=x<=min(w-1,max(xs))]
            overlaps=[both(active[x][n,0],active[x][n,1]) for n in nets]
            cnf.extend(CardEnc.atmost(overlaps,19-len(nets),vpool=p,encoding=EncType.seqcounter))
        for (n,j),_ in bits.items():
            if j:continue
            for x in loci[n]:
                if x<0 or x>=w:continue
                a,b=touch[n,x]
                cnf.append([-a,-b,less((n,0),(n,1)),less((n,1),(n,0))])
        # Rename the two H components so that the first physical attachment is
        # on component zero. Both are interchangeable for non-omitted nets.
        for n,xs in loci.items():
            if len(xs)>1:
                a,b=touch[n,xs[0]]
                cnf.append([-b,a])
    if details is not None:
        details['geometry']=(loci,bits,active,touch,less)
    return p,cnf,cost,base


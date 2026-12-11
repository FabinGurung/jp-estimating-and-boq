"""PCC foundation bedding calculations; quantities are not release decisions."""
from math import isfinite

def number(x, positive=False):
    if isinstance(x, bool) or not isinstance(x, (int,float)) or not isfinite(x) or x < 0 or (positive and x == 0):
        raise ValueError("Missing or invalid dimension")
    return x

def rectangular_bed(length, width, thickness, left, right, front, rear):
    l,w,t=map(lambda x:number(x,True),(length,width,thickness))
    a,b,c,d=map(number,(left,right,front,rear))
    return (l+a+b)*(w+c+d)*t

def union_volume(beds):
    """Axis-aligned beds in metres; each tuple is (x0,x1,y0,y1,z0,z1).
    Integrate coordinate cells once, including different thicknesses/levels."""
    beds=list(beds)
    for b in beds:
        if len(b)!=6 or any(not isinstance(v,(int,float)) or isinstance(v,bool) or not isfinite(v) for v in b) or any(b[i]>=b[i+1] for i in (0,2,4)):
            raise ValueError("Invalid bed bounds")
    axes=[sorted({b[i+j] for b in beds for j in (0,1)}) for i in (0,2,4)]
    volume=0.0
    for x,X in zip(axes[0],axes[0][1:]):
        for y,Y in zip(axes[1],axes[1][1:]):
            for z,Z in zip(axes[2],axes[2][1:]):
                if any(a<=x and X<=A and c<=y and Y<=C and e<=z and Z<=E for a,A,c,C,e,E in beds):
                    volume+=(X-x)*(Y-y)*(Z-z)
    return volume

def polygon_volume(vertices, thickness, *, simple_polygon_verified=False, nonoverlap_verified=False):
    """Single surveyed simple footprint; refuse unverified topology or overlap."""
    if not simple_polygon_verified or not nonoverlap_verified:
        raise ValueError("Polygon topology and disjoint scope must be verified")
    p=list(vertices)
    if len(p)<3 or any(len(v)!=2 or any(not isinstance(n,(int,float)) or not isfinite(n) for n in v) for v in p):
        raise ValueError("Invalid polygon")
    area=abs(sum(x*Y-X*y for (x,y),(X,Y) in zip(p,p[1:]+p[:1])))/2
    return number(area,True)*number(thickness,True)

def materials(volume, mix, dry_factor, cement_density, bag_weight, wastage=0, water_cement_ratio=None):
    v=number(volume); a,b,c=map(lambda x:number(x,True),mix)
    dry=v*number(dry_factor,True); total=a+b+c
    cement=dry*a/total*number(cement_density,True)
    sand=dry*b/total; aggregate=dry*c/total
    return {"cement_kg":cement,"cement_bags":cement/number(bag_weight,True),
            "sand_m3":sand,"sand_ft3":sand/0.028316846592,
            "aggregate_m3":aggregate,"aggregate_ft3":aggregate/0.028316846592,
            "water_l":None if water_cement_ratio is None else cement*number(water_cement_ratio),
            "procurement_allowance_m3":v*number(wastage),
            "status":"HOLD"}

if __name__=="__main__":
    from math import isclose
    assert isclose(rectangular_bed(2,1,.075,.1,.2,.05,.15),.207)
    assert isclose(union_volume([(0,2,0,2,0,.1),(1,3,0,2,0,.1)]),.6)
    assert isclose(union_volume([(0,2,0,2,0,.1),(0,2,0,2,.05,.15)]),.6)
    assert isclose(polygon_volume([(0,0),(2,0),(2,1),(0,1)],.1,simple_polygon_verified=True,nonoverlap_verified=True),.2)
    assert materials(1,(1,3,6),1.54,1440,50)["water_l"] is None
    assert materials(1,(1,3,6),1.54,1440,50)["status"]=="HOLD"
    for f in (lambda:rectangular_bed(1,1,.075,None,0,0,0),
              lambda:polygon_volume([(0,0),(1,0),(0,1)],.1),
              lambda:union_volume([(0,0,0,1,0,1)])):
        try: f()
        except ValueError: pass
        else: raise AssertionError("invalid input accepted")
    print("9 synthetic PCC checks passed; not live quantity evidence")

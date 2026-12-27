"""Nadir depth raster, 0.1 m codes in seven bits. Row 0 is north. 127 = unseen."""
import base64
from math import cos, sin, tan
import numpy as np

from survey import H,W,SIZE

class HeightMap:
    def __init__(self):
        self.raw=np.full((H,W),127,np.uint8)
        self.stamp=-1.
        self.cache=None
        self.samples=0

    def add(self, stamp, pose, depth):
        if pose is None or pose[2]<2 or stamp<=self.stamp or depth.ndim!=2:return
        x,y,z,yaw=pose
        h,w=depth.shape
        # Depth image carries the axial Z in metres, not the Euclidean ray range.
        v,u=np.nonzero(np.isfinite(depth)&(depth>.06)&(depth<z+.1))
        if not len(u):return
        d=depth[v,u]
        scale=d*(2*tan(1.38/2)/w)
        front=((h-1)*.5-v)*scale
        left=((w-1)*.5-u)*scale
        c,s=cos(yaw),sin(yaw)
        i=np.floor((x+front*c-left*s+25)/SIZE).astype(int)
        j=np.floor((20-y-front*s-left*c)/SIZE).astype(int)
        valid=(i>=0)&(i<W)&(j>=0)&(j<H)
        ids=j[valid]*W+i[valid]
        if ids.size==0:return
        elevation=np.rint((z-.16-d[valid])*10).clip(0,126).astype(np.uint8)
        # Keep the topmost hit per cell in this exposure. A later pass may clear it.
        flat=self.raw.ravel()
        flat[ids]=0
        np.maximum.at(flat,ids,elevation)
        self.cache=None
        self.samples+=1
        self.stamp=stamp

    def packed(self):
        if self.cache is None:
            bits=np.unpackbits(self.raw.reshape(-1,1),axis=1)[:,1:]
            self.cache=dict(height=base64.b64encode(np.packbits(bits)).decode("ascii"),
                            height_obs=int(np.count_nonzero(self.raw!=127)),
                            height_stamp=round(self.stamp,3),height_frames=self.samples)
        return self.cache

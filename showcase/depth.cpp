// Orthographic quad rasterizer. All screen coordinates are in pixels.
#include <algorithm>
#include <cmath>
#include <vector>
using namespace std;
struct Point { double x,y,z; };
extern "C" void draw(int size, int count, const Point* faces, const unsigned char* rgb, unsigned char* pixels){
    vector<double> depth(size*size,-1e6);
    for(int face=0;face<count;++face){
        const Point* q=faces+4*face;
        for(int tri=1;tri<3;++tri){
            Point a=q[0], b=q[tri], c=q[tri+1];
            double bx=b.x-a.x, by=b.y-a.y, cx=c.x-a.x, cy=c.y-a.y;
            double det=bx*cy-by*cx;
            if(det>=-1e-8) continue;
            int right=min(size-1,int(max({a.x,b.x,c.x})));
            int bottom=min(size-1,int(max({a.y,b.y,c.y})));
            for(int y=max(0,int(min({a.y,b.y,c.y})));y<=bottom;y++){
                for(int x=max(0,int(min({a.x,b.x,c.x})));x<=right;x++){
                    double u=((x-a.x)*cy-(y-a.y)*cx)/det;
                    double v=((y-a.y)*bx-(x-a.x)*by)/det;
                    if(min({u,v,1-u-v}) < -1e-8) continue;
                    int idx=y*size+x;
                    double z=a.z+u*(b.z-a.z)+v*(c.z-a.z);
                    if(z<=depth[idx]) continue;
                    depth[idx]=z;
                    copy_n(rgb+3*face,3,pixels+3*idx);
                }
            }
        }
    }
    // Short-range occlusion and edge highlights.
    for(int i=0;i<size*size;i++){
        if(depth[i]<-1e5) continue;
        double shade=1;
        for(int step:{1,-1,size,-size}){
            for(int radius:{2,6,15,30}){
                int j=i+step*radius;
                if(j<0 || j>=size*size || abs(i%size-j%size)>radius) continue;
                double gap=depth[j]-depth[i];
                if(gap>radius && gap<250) shade-=.042;
                if(radius==2 && gap<-6) shade+=.26;
            }
        }
        for(int c=0;c<3;c++) pixels[3*i+c]=min(255.,shade*pixels[3*i+c]);
    }
}

// SPDX-License-Identifier: GPL-3.0-or-later
// Meridian 01. The two builds use the same arithmetic, mesh layout and loops.
// Lengths in millimetres, angles in radians. A right-handed local XY dial.
// The Sculta Mesh writer above this module is extracted by compose.py.
use std::f64::consts::{PI, TAU};
fn usage() -> ! {
    eprintln!("meridian: invalid profile or station count");
    std::process::exit(2)
}
fn size(n: f64, max: usize) -> usize {
    if n < 1.0 || n > max as f64 || (n as usize) as f64 != n { usage(); }
    n as usize
}
fn check(n: usize, k: usize) {
    if n < 3 || k < 2 || n > 8_388_608/k { usage(); }
}

// Rounded rectangular section, traversed counter-clockwise. One explicit
// strip on every flat to avoid interpolating across chamfer shoulders.
fn corner(w: f64, h: f64, e: f64, j: usize, q: usize) -> (f64, f64) {
    let side = j/(q+1);
    let f = (j % (q+1)) as f64 / q as f64;
    let (s,c) = ((PI*0.5)*(side as f64 + f)).sin_cos();
    let x = if side==0 || side==3 {w*0.5-e} else {e-w*0.5};
    let y = if side<2 {h*0.5-e} else {e-h*0.5};
    (x+e*c, y+e*s)
}

fn join_closed(m: &mut Mesh, n: usize, rows: usize) {
    m.group("rolled");
    let mut j = 0;
    while j < rows {
        m.bridge(1+j*n,1+((j+1)%rows)*n,n,false,false);
        j+=1;
    }
}

// Plain or fluted bezel, turned journal, grip, or stepped setting.
fn turning(m: &mut Mesh, v: &[f64]) {
    if v.len()!=8 {usage();}
    let n=size(v[0],16384);
    let q=size(v[1],64);
    let (od,id,h,e)=(v[2],v[3],v[4],v[5]);
    let dents=v[6] as usize;
    let depth=v[7];
    if od-id <= e*2.0+depth || h<=e*2.0 || id<=0.0 || e<=0.0 ||
        dents>n/3 || depth<0.0 || depth>=od-id {usage();}
    let rows=4*(q+1);
    check(n,rows);
    let mut j=0;
    while j<rows {
        let (dx,z)=corner(od-id,h,e,j,q);
        let base=(od+id)*0.5+dx;
        let mut i=0;
        while i<n {
            let a=TAU*i as f64/n as f64;
            let (s,c)=a.sin_cos();
            let r=if dx>0.0 && dents>0 {
                base-0.5*depth*(1.0-(dents as f64*a).cos())
            }else{base};
            m.vertex(r*c,r*s,z);
            i+=1;
        }
        j+=1;
    }
    join_closed(m,n,rows);
}

// Interlaced cuts are real height samples on a closed annular dial.
// The margins remain level to seat the adjoining turned rings.
fn rose(m: &mut Mesh, v: &[f64]) {
    if v.len()!=8 {usage();}
    let n=size(v[0],16384);
    let q=size(v[1],2048);
    let (od,id,h,depth,arms,waves)=(v[2],v[3],v[4],v[5],v[6],v[7]);
    if id<=0.0 || od<=id || h<=depth || q<4 {usage();}
    let rows=q+3;
    check(n,rows);
    let mut j=0;
    while j<rows {
        let t=if j==0 {0.0} else if j>q {1.0} else {(j-1) as f64/q as f64};
        let r=od+(id-od)*t;
        let amp=depth*(t*14.0).min(1.0).min((1.0-t)*14.0);
        let mut i=0;
        while i<n {
            let a=TAU*i as f64/n as f64;
            let (s,c)=a.sin_cos();
            let z=if j==0 || j+1==rows {-0.5*h} else {
                let phase=arms*a+2.3*(t*TAU).sin();
                let u=(phase + t*TAU*waves).cos();
                let v=(phase - t*TAU*waves).cos();
                0.5*h-amp*(2.0-u-v)*0.25
            };
            m.vertex(r*c,r*s,z);
            i+=1;
        }
        j+=1;
    }
    join_closed(m,n,rows);
}

// Involute flanks above the base circle. A short radial root relief
// connects them to the dedendum. The rim remains hollow for the spokes.
fn gear(m: &mut Mesh, v: &[f64]) {
    if v.len()!=6 {usage();}
    let teeth=size(v[0],240);
    let q=size(v[1],64);
    let (module,id,h,e)=(v[2],v[3],v[4],v[5]);
    let pitch=0.5*module*teeth as f64;
    let pressure=20.0*PI/180.0;
    let base=pitch*pressure.cos();
    let tip=pitch+0.91*module;
    let root=pitch-1.14*module;
    let start=base.max(root+0.11*module);
    if id<=0.0 || root-id<=2.0*e || e<=0.0 || h<=2.0*e || teeth<8 {usage();}
    let step=TAU/teeth as f64;
    let half=step*0.235+pressure.sin()/pressure.cos()-pressure;
    let span=2*q+6;
    let n=teeth*span;
    check(n,8);
    let mut table=Vec::with_capacity(span);
    table.push((-step*0.5,root));
    let t0=((start/base)*(start/base)-1.0).max(0.0).sqrt();
    let t1=((tip/base)*(tip/base)-1.0).max(0.0).sqrt();
    let edge=half-(t0-t0.atan());
    table.push((-edge-0.035*step,root));
    let mut k=0;
    while k<=q {
        let t=t0+(t1-t0)*k as f64/q as f64;
        let a=half-(t-t.atan());
        table.push((-a.max(0.013*step),base*(1.0+t*t).sqrt()));
        k+=1;
    }
    table.push((0.0,tip));
    let mut i=q+2;
    while i>0 {
        let (a,r)=table[i];
        table.push((-a,r));
        i-=1;
    }
    if table.len()!=span {usage();}
    let mut j=0;
    while j<8 {
        let mut i=0;
        while i<n {
            let (delta,r)=table[i%span];
            let a=step*(i/span) as f64+delta;
            let (s,c)=a.sin_cos();
            let edge_r=if j<4 {r} else {id};
            let x=if j==0 || j==3 {edge_r-e} else if j==4 || j==7 {id+e} else {edge_r};
            let z=match j {
                0|7=>-h*0.5,
                1|6=>-h*0.5+e,
                2|5=>h*0.5-e,
                _=>h*0.5,
            };
            m.vertex(x*c,x*s,z);
            i+=1;
        }
        j+=1;
    }
    join_closed(m,n,8);
}

// A station is framed by the local horizontal normal and binormal.
// Open ends are capped by a centre fan, keeping each part closed.
fn rail(m: &mut Mesh, v: &[f64], spiral: bool) {
    if (spiral && v.len()!=9) || (!spiral && v.len()!=21) {usage();}
    let n=size(v[0],32768);
    let q=size(v[1],32);
    let e=v[2];
    let section=4*(q+1);
    check(section,n+1);
    let mut i=0;
    while i<=n {
        let t=i as f64/n as f64;
        let a=1.0-t;
        let (x,y,z,dx,dy,dz,w,h)=if spiral {
            let ang=v[5]+t*v[6];
            let (s,c)=ang.sin_cos();
            let r=v[3]+t*(v[4]-v[3]);
            let slope=v[4]-v[3];
            (r*c,r*s,0.0,slope*c-r*s*v[6],slope*s+r*c*v[6],0.0,v[7],v[8])
        } else {
            let mut pos=[0.0;3];
            let mut vel=[0.0;3];
            let mut k=0;
            while k<3 {
                let (p0,p1,p2,p3)=(v[3+k],v[6+k],v[9+k],v[12+k]);
                pos[k]=a*a*a*p0+3.0*a*a*t*p1+3.0*a*t*t*p2+t*t*t*p3;
                vel[k]=a*a*(p1-p0)+2.0*a*t*(p2-p1)+t*t*(p3-p2);
                k+=1;
            }
            let w=a*a*v[15]+2.0*a*t*v[16]+t*t*v[17];
            let h=a*a*v[18]+2.0*a*t*v[19]+t*t*v[20];
            (pos[0],pos[1],pos[2],vel[0],vel[1],vel[2],w,h)
        };
        let planar=(dx*dx+dy*dy).sqrt();
        let speed=(dx*dx+dy*dy+dz*dz).sqrt();
        if planar<=1.0e-10 || e<=0.0 || h<=2.0*e || w<=2.0*e {usage();}
        let (nx,ny)=(-dy/planar,dx/planar);
        let (bx,by,bz)=(-ny*dz/speed,nx*dz/speed,planar/speed);
        if i==0 {m.vertex(x,y,z);}
        let mut k=0;
        while k<section {
            let (u,v)=corner(w,h,e,k,q);
            m.vertex(x+u*nx+v*bx,y+u*ny+v*by,z+v*bz);
            k+=1;
        }
        if i==n {m.vertex(x,y,z);}
        i+=1;
    }
    m.group("start");
    m.bridge(1,2,section,true,false);
    m.group("rail");
    let mut i=0;
    while i<n {
        m.bridge(2+i*section,2+(i+1)*section,section,false,false);
        i+=1;
    }
    m.group("end");
    m.bridge(2+n*section,2+(n+1)*section,section,false,true);
}

// Stepped circular bands with a closed trapezoidal or custom cross section.
// Supply radii and elevations in CCW order as viewed with radius to the right.
fn section_ring(m: &mut Mesh, v: &[f64]) {
    if v.len()<7 || v.len()%2==0 {usage();}
    let n=size(v[0],16384);
    let rows=(v.len()-1)/2;
    check(n,rows);
    let mut j=0;
    while j<rows {
        let (r,z)=(v[1+2*j],v[2+2*j]);
        if r<=0.0 {usage();}
        let mut i=0;
        while i<n {
            let (s,c)=(TAU*i as f64/n as f64).sin_cos();
            m.vertex(r*c,r*s,z);
            i+=1;
        }
        j+=1;
    }
    let mut j=0;
    while j<rows {
        m.group("facet");
        m.bridge(1+j*n,1+((j+1)%rows)*n,n,false,false);
        j+=1;
    }
}

fn main() {
    let args: Vec<String>=std::env::args().collect();
    if args.len()<3 {usage();}
    let mut v=Vec::with_capacity(args.len()-2);
    let mut i=2;
    while i<args.len() {
        let x: f64=args[i].parse().unwrap();
        if !x.is_finite() || x.abs()>1000000.0 {usage();}
        v.push(x);
        i+=1;
    }
    let mut m=Mesh::new();
    match args[1].as_str() {
        "turn"=>turning(&mut m,&v),
        "rose"=>rose(&mut m,&v),
        "gear"=>gear(&mut m,&v),
        "arc"=>rail(&mut m,&v,true),
        "beam"=>rail(&mut m,&v,false),
        "ring"=>section_ring(&mut m,&v),
        _=>usage(),
    }
    m.finish();
}

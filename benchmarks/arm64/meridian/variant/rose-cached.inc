// Same cuts as the reference algorithm. Let p=arms*a+b, q=waves*t*TAU.
// cos(p+q)+cos(p-q) = 2*cos(p)*cos(q). Cache sin/cos(arms*a) and
// sin/cos(a) per column and compute b and q once per row. No table of
// mesh vertices or approximate trigonometry. Storage is 32 bytes/column.
fn rose(m: &mut Mesh, v: &[f64]) {
    if v.len()!=8 {usage();}
    let n=size(v[0],16384);
    let q=size(v[1],2048);
    let (od,id,h,depth,arms,waves)=(v[2],v[3],v[4],v[5],v[6],v[7]);
    if id<=0.0 || od<=id || h<=depth || q<4 {usage();}
    let rows=q+3;
    check(n,rows);
    let mut columns=Vec::with_capacity(n);
    let mut i=0;
    while i<n {
        let a=TAU*i as f64/n as f64;
        let (s,c)=a.sin_cos();
        let (sa,ca)=(arms*a).sin_cos();
        columns.push((c,s,ca,sa));
        i+=1;
    }
    let mut j=0;
    while j<rows {
        let t=if j==0 {0.0} else if j>q {1.0} else {(j-1) as f64/q as f64};
        let r=od+(id-od)*t;
        let amp=depth*(t*14.0).min(1.0).min((1.0-t)*14.0);
        let (sb,cb)=(2.3*(t*TAU).sin()).sin_cos();
        let wave=(t*TAU*waves).cos();
        let u=cb*wave;
        let v=sb*wave;
        let base=if j==0 || j+1==rows {-0.5*h} else {0.5*h};
        let mut i=0;
        while i<n {
            let (c,s,ca,sa)=columns[i];
            let z=base-0.5*amp*(1.0-(ca*u-sa*v));
            m.vertex(r*c,r*s,z);
            i+=1;
        }
        j+=1;
    }
    join_closed(m,n,rows);
}

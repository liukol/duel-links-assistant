// Rasterize the geometric mark from the header at common Windows icon sizes.
const fs=require('fs')
const layers=[
 [[2,11],[18,2],[30,8],[14,17]],
 [[2,15],[14,21],[30,12],[30,16],[14,25],[2,19]],
 [[2,23],[14,29],[30,20],[30,24],[14,33],[2,27]]
]
function inside(p,x,y){
 let hit=false
 for(let i=0,j=p.length-1;i<p.length;j=i++){
  const [a,b]=p[i],[c,d]=p[j]
  if((b>y)!=(d>y)&&x<(c-a)*(y-b)/(d-b)+a)hit=!hit
 }
 return hit
}
const sizes=[16,24,32,48,64,128,256],icon=Buffer.alloc(6+16*sizes.length)
icon.writeUInt16LE(1,2);icon.writeUInt16LE(sizes.length,4)
let parts=[icon],pos=icon.length
for(const [n,s] of sizes.entries()){
 const data=Buffer.alloc(40+s*s*4+Math.ceil(s/32)*4*s)
 data.writeInt32LE(40);data.writeInt32LE(s,4);data.writeInt32LE(s*2,8);data.writeInt16LE(1,12);data.writeInt16LE(32,14)
 for(let y=0;y<s;y++)for(let x=0;x<s;x++){
  const a=x*40/s-4,b=y*40/s-3
  if(Math.hypot(Math.max(0,Math.abs(a-16)-11),Math.max(0,Math.abs(b-17)-11))>8)continue
  const col=layers.some(p=>inside(p,a,b))?0xff80e5cc:0xff112432
  data.writeUInt32LE(col,40+4*((s-y-1)*s+x))
 }
 const off=6+n*16;icon[off]=icon[off+1]=s%256;icon.writeInt16LE(1,off+4);icon.writeInt16LE(32,off+6)
 icon.writeInt32LE(data.length,off+8);icon.writeInt32LE(pos,off+12);parts.push(data);pos+=data.length
}
fs.writeFileSync('win/dlpro.ico',Buffer.concat(parts))

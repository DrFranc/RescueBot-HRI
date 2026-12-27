/* Offline deterministic tests of the real map.js methods. No browser or network. */
const assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const map=path.resolve(__dirname,'../../RescueBot-HRI/fleet/web/map.js');
let now=1000;
const {Atlas,Stage}=vm.runInNewContext(fs.readFileSync(map,'utf8')+'\n;({Atlas,Stage})',
    {atob,performance:{now:()=>now}});
const a=Object.create(Atlas.prototype);
Object.assign(a,{poses:new Map(),draw(){},updateGrid(){},layers:{targets:true,scenic:true}});
const packet=(x,estop=false)=>({ready:true,estop,devices:['uav','g1','g2'].map(id=>({id,x,y:0,z:0,yaw:0})),
    targets:[], scene:{fires:[{id:'F01',detected:true,x:2,y:1,z:5,size:1},{id:'F02',detected:false}]}});
let max=0;
for(let phase=0;phase<400;phase++){
    now+=2000;
    a.setState(packet(0));
    a.pushPoses(packet(1).devices);
    const end=now;
    now+=phase;
    while(now-end<1000){
        a.setState(packet(2));
        if(a.poses.get('g1').to.x===2)break;
        now+=400;
    }
    assert.equal(a.poses.get('g1').to.x,2);
    assert.ok(now-end<1000);
    max=Math.max(max,now-end);
}
a.pushPoses(packet(3).devices);
a.setState(packet(4,true));
a.pushPoses(packet(5).devices);
assert.equal(a.pose('g1',now).x,4);
const before=JSON.stringify(a.state);
assert.equal(a.fires().length,1);
a.layers.scenic=false;
assert.equal(a.fires().length,0);
assert.equal(JSON.stringify(a.state),before);

let unpacked;
const g={activeTexture(){},bindTexture(){},pixelStorei(){},texSubImage2D(...args){unpacked=args.at(-1)}};
const values=Array.from({length:50000},(_,i)=>i%128);
const bits=values.map(v=>v.toString(2).padStart(7,'0')).join('');
const packed=Buffer.from(bits.match(/.{8}/g).map(x=>parseInt(x,2))).toString('base64');
Stage.prototype.setHeight.call({g},packed);
assert.deepEqual(Array.from(unpacked),values);
console.log('400 disconnect offsets, worst fallback to state:',max,'ms. Stop, fire isolation and all 50000 depth cells OK.');

import * as T from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

export function mountStack(canvas: HTMLCanvasElement, names: string[], select: (i:number)=>void) {
  const renderer = new T.WebGLRenderer({ canvas, antialias:true, alpha:true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-4,4,4,-4,.1,50);
  camera.position.set(0,6,12);
  camera.lookAt(0,0,0);
  const group = new T.Group();
  const key = new T.DirectionalLight(0xfff7dc,3);
  key.position.set(-4,7,4);
  const rim = new T.DirectionalLight(0x8affec,4);
  rim.position.set(4,2,-4);
  scene.add(group,key,rim,new T.HemisphereLight(0xf3fbff,0x404756,1.7));
  const geometry = new RoundedBoxGeometry(4.8,.36,2.95,5,.16);
  const plane = new T.PlaneGeometry(4.48,2.63);
  const cards = names.map((name,i)=>{
    const material = new T.MeshStandardMaterial({metalness:.43,roughness:.28});
    const card = new T.Mesh(geometry,material);
    const face = document.createElement('canvas');
    face.width=896;
    face.height=526;
    const ctx=face.getContext('2d')!;
    ctx.strokeStyle='#ffffff75';
    ctx.lineWidth=3;
    ctx.beginPath();
    ctx.roundRect(3,3,890,520,26);
    ctx.stroke();
    for(let j=0;j<32;j++){
      ctx.beginPath();
      ctx.ellipse(740,235,125+j*4,48+j*5,j*.037,0,Math.PI*2);
      ctx.stroke();
    }
    ctx.fillStyle='#fff';
    ctx.font='bold 35px monospace';
    ctx.fillText('0'+(i+1)+'   /   TALLYVRO',35,66);
    ctx.font='600 49px Segoe UI, sans-serif';
    ctx.fillText(name,35,478,680);
    const texture = new T.CanvasTexture(face);
    texture.colorSpace=T.SRGBColorSpace;
    const label = new T.Mesh(plane,new T.MeshBasicMaterial({map:texture,transparent:true,depthWrite:false}));
    label.rotation.x=-Math.PI/2;
    label.position.y=.182;
    card.add(label);
    group.add(card);
    return {card,label,texture};
  });
  let selected=0, yaw=-.48, frame=0, last=0;
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  function render(now:number){
    const ease=reduce.matches || !last ? 1 : 1-Math.exp(-Math.min(now-last,50)/80);
    last=now;
    group.rotation.y+=(yaw-group.rotation.y)*ease;
    let moving=Math.abs(yaw-group.rotation.y)>.001;
    cards.forEach(({card},i)=>{
      const z=i===selected ? .86 : -.18;
      card.position.z+=(z-card.position.z)*ease;
      card.position.y=((cards.length-1)/2-i)*Math.min(1.35,4.1/Math.max(1,cards.length-1));
      card.material.color.set(i===selected ? 0x208876 : 0x384554);
      moving ||= Math.abs(z-card.position.z)>.001;
    });
    renderer.render(scene,camera);
    frame=moving ? requestAnimationFrame(render) : 0;
  }
  function draw(){ if(!frame){last=performance.now();frame=requestAnimationFrame(render);} }
  const resize=new ResizeObserver(()=>{
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h)return;
    renderer.setSize(w,h,false);
    camera.top=Math.max(3.55,3.65*h/w);
    camera.bottom=-camera.top;
    camera.right=camera.top*w/h;
    camera.left=-camera.right;
    camera.updateProjectionMatrix();
    draw();
  });
  resize.observe(canvas);
  let start=0, angle=0;
  canvas.onpointerdown=e=>{
    start=e.clientX;
    angle=yaw;
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(canvas.hasPointerCapture(e.pointerId)){
      yaw=angle+(e.clientX-start)*.012;
      draw();
    }
  };
  canvas.onpointerup=e=>{
    if(Math.abs(e.clientX-start)>5)return;
    const rect=canvas.getBoundingClientRect();
    const ray=new T.Raycaster();
    ray.setFromCamera(new T.Vector2(2*(e.clientX-rect.left)/rect.width-1,1-2*(e.clientY-rect.top)/rect.height),camera);
    const hit=ray.intersectObjects(group.children,false)[0];
    if(hit)select(group.children.indexOf(hit.object));
  };
  render(0);
  return {
    update(index:number){selected=index;draw();},
    reset(){yaw=-.48;draw();},
    dispose(){
      resize.disconnect();
      cancelAnimationFrame(frame);
      canvas.onpointerdown=canvas.onpointermove=canvas.onpointerup=null;
      cards.forEach(({card,label,texture})=>{card.material.dispose();label.material.dispose();texture.dispose();});
      geometry.dispose();
      plane.dispose();
      renderer.dispose();
    }
  };
}

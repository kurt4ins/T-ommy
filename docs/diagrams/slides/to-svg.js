// Renders a slide page and converts its DOM into a standalone SVG (real <rect>/<text>, no foreignObject).
// Usage: node to-svg.js <page.html> <out.svg> [x y w h]  (crop box, default whole 1920x1080; the title is dropped)
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{
 const [,,page,out,...crop]=process.argv;
 const b=await chromium.launch();const p=await b.newPage({viewport:{width:1920,height:1080}});
 await p.goto('file://'+require('path').resolve(page));await p.evaluate(()=>document.fonts.ready);
 const svg=await p.evaluate((crop)=>{
  document.querySelector('.title')?.remove();
  const root=document.getElementById('canvas');
  const esc=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  const layers={0:[],1:[],2:[],3:[]};
  const layerOf=el=>{for(let e=el;e&&e!==root;e=e.parentElement){const z=getComputedStyle(e).zIndex;if(z!=='auto')return +z;}return 3;};
  const transparent=c=>!c||c==='transparent'||/rgba\(.*,\s*0\)$/.test(c);
  // boxes and backgrounds
  for(const el of root.querySelectorAll('*')){
    if(el.closest('svg'))continue;
    const cs=getComputedStyle(el),r=el.getBoundingClientRect();if(!r.width)continue;
    const bw=parseFloat(cs.borderTopWidth)||0,bg=cs.backgroundColor;
    if(transparent(bg)&&!bw)continue;
    const rx=parseFloat(cs.borderTopLeftRadius)||0, ry=(cs.borderTopLeftRadius.split(' ')[1]?parseFloat(cs.borderTopLeftRadius.split(' ')[1]):rx);
    const dash=cs.borderTopStyle==='dashed'?` stroke-dasharray="${bw*3.5} ${bw*2.5}"`:'';
    const h=bw/2;
    layers[layerOf(el)].push(`<rect x="${r.x+h}" y="${r.y+h}" width="${r.width-bw}" height="${r.height-bw}" rx="${Math.min(rx,r.width/2)}" ry="${Math.min(ry,r.height/2)}" fill="${transparent(bg)?'none':bg}"${bw?` stroke="${cs.borderTopColor}" stroke-width="${bw}"`:''}${dash}/>`);
  }
  // text, one <text> per rendered line
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let n;
  while((n=walker.nextNode())){
    if(n.parentElement.closest('svg')||!n.data.trim())continue;
    const el=n.parentElement,cs=getComputedStyle(el),fs=parseFloat(cs.fontSize);
    const center=cs.textAlign==='center'&&!el.closest('.elabel');const lines=[];const rg=document.createRange();
    for(let i=0;i<n.data.length;i++){rg.setStart(n,i);rg.setEnd(n,i+1);const rr=rg.getClientRects()[0];if(!rr)continue;
      let L=lines.find(l=>Math.abs(l.top-rr.top)<fs*0.5);if(!L){L={top:rr.top,x:Infinity,r:-Infinity,t:''};lines.push(L);}L.t+=n.data[i];if(n.data[i].trim()){L.x=Math.min(L.x,rr.x);L.r=Math.max(L.r,rr.right);}}
    for(const L of lines){const t=L.t.replace(/\s+/g,' ');const s=t.trim();if(!s)continue;
      const base=L.top+fs*0.96875;
      layers[layerOf(el)].push(`<text x="${(center?(L.x+L.r)/2:L.x).toFixed(1)}"${center?' text-anchor="middle"':''} y="${base.toFixed(1)}" font-size="${fs}" font-weight="${cs.fontWeight}" fill="${cs.color}"${/Mono/.test(cs.fontFamily)?' font-family="JetBrains Mono, Menlo, monospace"':''}>${esc(s)}</text>`);}
  }
  const s=root.querySelector('svg');
  layers[1].unshift(s.innerHTML);
  const [x,y,w,h]=crop.length?crop.map(Number):[0,0,1920,1080];
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${x} ${y} ${w} ${h}" width="${w}" height="${h}" font-family="Inter, 'Helvetica Neue', Arial, sans-serif">\n<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#ffffff"/>\n`+[0,1,2,3].map(k=>layers[k].join('\n')).join('\n')+'\n</svg>\n';
 },crop);
 fs.writeFileSync(out,svg);await b.close();
})();

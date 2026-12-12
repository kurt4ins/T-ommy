// Minimal diagram renderer: boxes (absolute divs) + orthogonal arrows (SVG).
function render(spec){
  const root=document.getElementById('canvas');
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('width',1920);svg.setAttribute('height',1080);
  svg.innerHTML=`<defs>
   <marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#5B616B"/></marker>
   <marker id="ag" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#2A9D62"/></marker>
   <marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#D93643"/></marker></defs>`;
  for(const g of spec.groups||[]){const d=document.createElement('div');d.className='group '+(g.cls||'');Object.assign(d.style,{left:g.x+'px',top:g.y+'px',width:g.w+'px',height:g.h+'px'});d.innerHTML=`<div class="glabel" style="${g.right?"left:auto;right:20px":""}">${g.label}</div>`;root.appendChild(d);}
  root.appendChild(svg);
  for(const e of spec.edges){
    const p=document.createElementNS('http://www.w3.org/2000/svg','polyline');
    p.setAttribute('points',e.pts.map(q=>q.join(',')).join(' '));
    const col={g:'#2A9D62',r:'#D93643'}[e.c]||'#5B616B';
    p.setAttribute('fill','none');p.setAttribute('stroke',col);p.setAttribute('stroke-width',e.c?2.4:2);
    p.setAttribute('stroke-linejoin','round');
    if(e.dash)p.setAttribute('stroke-dasharray','7 5');
    if(!e.na)p.setAttribute('marker-end',`url(#${e.c?'a'+e.c:'a'})`);
    svg.appendChild(p);
    if(e.label){const l=document.createElement('div');l.className='elabel '+(e.c||'');l.innerHTML=e.label;
      Object.assign(l.style,{left:e.l[0]+'px',top:e.l[1]+'px'});if(e.la)l.style.transform='translate(-50%,-50%)';root.appendChild(l);}
  }
  for(const b of spec.boxes){const d=document.createElement('div');d.className='box '+(b.cls||'');
    Object.assign(d.style,{left:b.x+'px',top:b.y+'px',width:b.w+'px',height:b.h+'px'});d.innerHTML=b.html;root.appendChild(d);}
}

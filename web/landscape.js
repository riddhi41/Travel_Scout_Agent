// A small, deterministic vector landscape. The watchtower stays over the right edge of the form.
function landscape() {
  const canvas = document.querySelector('#landscape')
  const w = canvas.clientWidth, h = 310
  const x = w / 2 + Math.min(335,w*.34)
  let seed = 453
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647
  const path = (d,fill) => '<path d="'+d+'" fill="'+fill+'"/>'
  function pine(a,b,size,color){
    let points = 'M0 0'
    for (const side of [-1,1]) {
      for (let i=1;i<15;i++){
        const y = side<0?i:15-i, wide=(y*.78+1.5)*(1+random()*.45)
        points+='L'+side*(wide*(side<0?.45:1))+' '+(y*4-3)+'L'+side*(wide*(side<0?1:.45))+' '+(y*4+random()*3)
      }
      if(side<0) points+='L-1 55 -1 65 1 65 1 55'
    }
    return '<g transform="translate('+a+' '+(b-size)+') scale('+size/65+')" fill="'+color+'"><path d="'+points+'Z"/></g>'
  }
  function layer(color, points, roughness, trees=0){
    let d='M0 310', forest='', y, z=0
    for(let i=0; i<w+4;i+=3) {
      const offset=i-x
      let idx=points.findIndex(p=>p[0]>=offset)
      if(idx===-1)idx=points.length-1
      idx=Math.max(idx,1)
      const [a,b]=points[idx-1], [c,e]=points[idx]
      z=z*.8+(random()-.5)*roughness
      y=b+(e-b)*(offset-a)/(c-a)+z+Math.sin(i*.07)*1.4
      d+='L'+i+' '+y.toFixed(1)
      if(trees && i%6===0) forest+=pine(i,y+6,6+random()*trees,color)
    }
    return path(d+'V310Z',color)+forest
  }
  let scene='<svg width="100%" height="310" xmlns="http://www.w3.org/2000/svg"><defs>'+
    '<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#e9f3ed"/><stop offset=".52" stop-color="#fff5da"/><stop offset="1" stop-color="#e8eddb"/></linearGradient>'+
    '<radialGradient id="mist"><stop stop-color="#fafbf5"/><stop offset=".48" stop-color="#fafbf5" stop-opacity=".96"/><stop offset="1" stop-color="#fafbf5" stop-opacity="0"/></radialGradient>'+
    '<filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".67" numOctaves="3" stitchTiles="stitch"/></filter></defs>'+
    '<rect width="100%" height="100%" fill="url(#sky)"/><circle cx="'+(x-128)+'" cy="97" r="47" fill="#f8c674"/>'
  scene+=layer('#d5dfca',[[-2400,80],[-1000,118],[-550,166],[-260,115],[-202,128],[-106,82],[-80,97],[25,61],[100,106],[255,49],[460,130],[2300,90]],4)
  scene+=layer('#afccbd',[[-2400,64],[-1100,101],[-860,174],[-440,185],[-300,148],[-245,157],[-154,118],[-88,135],[74,83],[120,117],[175,100],[320,162],[2400,60]],3)
  scene+=layer('#84b1a1',[[-2200,100],[-1080,145],[-915,186],[-605,195],[-400,166],[-275,182],[-218,153],[-150,165],[-16,136],[78,161],[210,97],[270,137],[450,100],[2000,100]],2,9)
  scene+=layer('#548f7f',[[-2500,125],[-1130,155],[-910,220],[-500,245],[-338,203],[-247,191],[-147,201],[-52,169],[32,201],[120,154],[199,139],[320,120],[550,195],[2500,170]],2.5,17)
  scene+='<g transform="translate('+x+' 64)" stroke="#234e43" stroke-linejoin="round">'+
    '<g fill="none" stroke-width="3"><path d="M-17 42 -26 133M17 42 26 133M-16 44 22 87 -23 87 17 44M-22 87 27 133M22 87 -27 133M-22 87H22"/></g>'+
    '<path fill="#f5c776" stroke-width="3" d="M-20 16h40v24h-40z"/>'+
    '<path fill="#254e43" d="M-22 30h44v10h-44zM-29 17 0 2 29 17Z"/>'+
    '<path d="M0 5v-13M-11 16v14M0 16v14M11 16v14M-29 40V30H29V40M-25 30v10M25 30v10" stroke-width="2"/>'+
    '<path d="M-32 41H32" stroke-width="5"/></g>'
  scene+=layer('#2f6a5a',[[-2400,120],[-1070,206],[-908,244],[-535,270],[-380,234],[-180,236],[-68,202],[0,183],[87,200],[235,152],[470,208],[2300,150]],2,24)
  scene+=layer('#1e5146',[[-2400,160],[-1150,200],[-820,278],[-500,287],[-190,270],[-50,220],[35,201],[112,224],[239,185],[400,170],[2500,210]],2,37)
  for(let i=0;i<Math.max(0,w-x-62);i+=10+random()*14)scene+=pine(x+66+i,238+random()*40,55+random()*Math.min(160,36+i*.55),'#17493e')
  scene+='<ellipse cx="'+(w/2-250)+'" cy="100" rx="590" ry="315" fill="url(#mist)"/>'
  for(const [u,v,s] of [[-230,55,1],[-190,72,.75],[-196,42,.5],[-56,48,.6]]){
    if(w < 780 && u < -60)continue
    scene+='<path transform="translate('+(x+u)+' '+v+') scale('+s+')" d="M-10-2Q-3-2 0 3Q3-3 10-5" fill="none" stroke="#45635a" stroke-width="1.7" stroke-linecap="round"/>'
  }
  scene+='<rect width="100%" height="100%" filter="url(#grain)" opacity=".09"/></svg>'
  canvas.innerHTML=scene
}
landscape()
window.addEventListener('resize',landscape)

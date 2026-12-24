// Run with Node and Playwright (Chromium). Set CHROME_PATH to use a local Chromium build.
// The app itself needs only the exported PNGs and CSS.
import fs from 'node:fs';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const dir = 'app/static/images';
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH });
try {
  const page = await browser.newPage();
  const { pngs, icons } = await page.evaluate(async ({ artwork, face }) => {
    const font = new FontFace('Schibsted', 'url(data:font/woff2;base64,' + face + ')', {weight:'100 900'});
    document.fonts.add(await font.load());
    const art = new Image();
    art.src = 'data:image/webp;base64,' + artwork;
    await art.decode();
    const canvas = document.createElement('canvas');
    const c = canvas.getContext('2d');
    const pngs = {};
    const size = (w,h) => { canvas.width = w; canvas.height = h; };
    const save = name => { pngs[name] = canvas.toDataURL().split(',')[1]; };

    // Three crests, each carrying the end of the curve into the next line.
    function mark(x,y,width) {
      c.save();
      c.translate(x,y);
      c.scale(width/40,width/40);
      c.fillStyle = '#006b67';
      for (let i = 0; i < 3; i++) {
        c.beginPath();
        c.moveTo(1,10);
        c.bezierCurveTo(14,-8,24,15,39,2);
        c.lineTo(39,10);
        c.bezierCurveTo(24,24,14,0,1,18);
        c.fill();
        c.translate(0,10.2);
      }
      c.restore();
    }
    size(256,256);
    mark(0,0,256);
    save('relay');

    // Each symbol is drawn on a 24-unit grid. The unusual corner cuts echo the mark.
    function line(x,y,...segments) {
      c.beginPath();
      c.moveTo(x,y);
      for (const coords of segments) {
        if (coords.length === 2) c.lineTo(...coords);
        else c.quadraticCurveTo(...coords);
      }
      c.stroke();
    }
    function oval(x,y,rx,ry=rx,fill=false) {
      c.beginPath();
      c.ellipse(x,y,rx,ry,0,0,2*Math.PI);
      if (fill) c.fill(); else c.stroke();
    }
    function box(x,y,w,h,r=3) {
      c.beginPath(); c.roundRect(x,y,w,h,r); c.stroke();
    }
    const drawings = {
      back() { line(20,12,[4,12]); line(10,5,[3,12],[10,19]); },
      forward() { line(4,12,[20,12]); line(14,5,[21,12],[14,19]); },
      send() { line(12,21,[12,4]); line(5,11,[12,3],[19,11]); },
      close() { line(5,5,[19,19]); line(5,19,[19,5]); },
      plus() { line(4,12,[20,12]); line(12,4,[12,20]); },
      mail() { box(2,5,20,14,[4,4,2,2]); line(3,7,[10,12],[12,13.5,14,12],[21,7]); },
      lock() { box(4.5,10,15,11,[2,2,4,4]); line(7.5,10,[7.5,7],[7.5,2,12,2],[16.5,2,16.5,7],[16.5,10]); line(12,14.5,[12,16.5]); },
      eye() { line(2,12,[11,0,22,12],[13,24,2,12]); oval(12,12,3); },
      hidden() { line(2,11,[12,24,22,11]); line(5,14,[3,17]); line(12,18,[12,21]); line(19,14,[21,17]); },
      building() { line(2,21,[22,21]); line(4,21,[4,6],[14,2],[14,21]); line(14,9,[20,11],[20,21]); for(let y=9;y<18;y+=4) line(8,y,[10,y-.6]); },
      moon() { line(13,2,[2,3,3,14],[4,22,13,21],[20,20,22,13],[16,16,12,11],[9,7,13,2]); },
      sun() { oval(12,12,5); c.translate(12,12); for(let i=0;i<8;i++) { line(0,8,[0,10.5]); c.rotate(Math.PI/4); } },
      rail() { box(2,4,20,16,[5,3,3,5]); line(9,4,[9,20]); line(5.5,9,[5.5,12]); },
      compose() { line(11,4,[7,4],[3,4,3,8],[3,17],[3,21,7,21],[16,21],[20,21,20,17],[20,13]); line(9,15,[10,11],[19,2],[22,5],[13,14],[9,15]); },
      tune() { line(3,7,[8,7]); line(14,7,[21,7]); line(3,17,[11,17]); line(17,17,[21,17]); oval(11,7,3); oval(14,17,3); },
      logout() { line(12,3,[6,3],[3,3,3,6],[3,18],[3,21,6,21],[12,21]); line(10,12,[22,12]); line(17,7,[22,12],[17,17]); },
      memory() { line(2,7,[12,2],[22,7],[12,12],[2,7]); line(2,12,[12,17],[22,12]); line(2,17,[12,22],[22,17]); },
      key() { oval(8.5,8.5,6); line(13,13,[21,21]); line(16,16,[19,13]); line(19,19,[21.5,16.5]); oval(7,7,1,1,true); },
      dashboard() { box(3,3,7,18); box(14,3,7,7); box(14,14,7,7); },
      database() { oval(12,6,8,3.5); line(4,6,[4,18],[12,25,20,18],[20,6]); line(4,12,[12,19,20,12]); },
      refresh() { line(20,9,[17,1,9,4],[2,6,4,15],[7,23,16,20],[19,19,21,15]); line(14,9,[21,9],[21,2]); },
      search() { oval(10.5,10.5,7.5); line(16,16,[21,21]); },
      chat() { line(4,20,[4,16],[1,12,3,8],[5,4,12,4],[21,4,21,11],[21,19,10,18],[4,20]); line(8,11,[15,11]); },
      paper() { line(5,3,[14,3],[20,9],[20,21],[5,21],[5,3]); line(14,3,[14,9],[20,9]); line(9,15,[15,15]); },
      conflict() { line(12,3,[22,20],[2,20],[12,3]); line(12,9,[12,13]); oval(12,16,1,1,true); },
    };
    const icons = Object.keys(drawings);
    size(96,96*icons.length);
    icons.forEach((key,i) => {
      c.save();
      c.scale(4,4); c.translate(0,i*24);
      c.lineCap = c.lineJoin = 'round';
      c.lineWidth = 1.8;
      drawings[key]();
      c.restore();
    });
    save('symbols');
    function label(text,x,y,weight,px,color = '#072f32') {
      c.font = weight + ' ' + px + 'px Schibsted';
      c.letterSpacing = -px*.04+'px';
      c.fillStyle = color;
      c.fillText(text,x,y);
    }
    for (const [kind,w,h] of [['readme-banner',1200,160],['demo-banner',1200,200],['social-preview',1280,640]]) {
      size(w,h);
      const social = h === 640;
      const demo = h === 200;
      const y = social ? 146 : h/2;
      c.drawImage(art,0,art.height*.23,art.width,art.height*.54,w*.21,0,w*.79,h);
      const fade = c.createLinearGradient(w*.43,0,w*.86,0);
      fade.addColorStop(0,'#fafbf8'); fade.addColorStop(1,'#fafbf800');
      c.fillStyle = fade; c.fillRect(0,0,w,h);
      mark(48,y-31,62);
      label('Relay',124,y+19,730,56);
      if (social) {
        label('Private conversations.',48,325,600,64);
        label('Shared knowledge.',48,401,600,64);
      } else {
        label(demo ? 'Watch the Relay demo  →' : 'Shared memory. Standardized tools.',338,y+9,550,28);
      }
      save('relay-'+kind);
    }
    return { pngs, icons };
  }, { artwork: fs.readFileSync(dir+'/current.webp','base64'), face: fs.readFileSync('app/static/fonts/schibsted-grotesk-latin-wght-normal.woff2','base64') });
  for (const [name,data] of Object.entries(pngs)) fs.writeFileSync(dir+'/'+name+'.png',Buffer.from(data,'base64'));
  fs.writeFileSync('app/static/symbols.css', '/* Generated by scripts/generate-brand-assets.mjs */\n' +
    icons.map((name,i) => '[data-icon="'+name+'"] { mask-position: 0 '+Number((100*i/(icons.length-1)).toFixed(5))+'%; }\n').join(''));
} finally {
  await browser.close();
}

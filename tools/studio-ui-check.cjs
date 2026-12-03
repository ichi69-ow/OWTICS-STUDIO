const fs=require('fs'),vm=require('vm');
const html=fs.readFileSync(require('path').join(__dirname,'../apps/studio-hub/index.html'),'utf8');
const js=html.match(/<script>([\s\S]*)<\/script>/)[1];new vm.Script(js);
if(!html.includes('textContent')||html.includes('innerHTML'))throw Error('UI must render untrusted data as text');
console.log('PASS: UI JavaScript syntax and text-only data rendering');

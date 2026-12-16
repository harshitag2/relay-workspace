/* Bundle the official Web SDK locally; no third-party script CDN is required. */
const path=require('node:path'),fs=require('node:fs'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..');
const modules=[path.join(root,'node_modules'),path.join(root,'data/browser-voice-build/node_modules')];
const resolve=name=>require.resolve(name,{paths:modules});
const esbuild=require(resolve('esbuild'));
const out=path.join(root,'static/vendor');fs.mkdirSync(out,{recursive:true});
esbuild.buildSync({stdin:{contents:'import Vapi from "@vapi-ai/web"; window.RelayVapi = Vapi;',resolveDir:root,sourcefile:'relay-voice-sdk-entry.js'},
  nodePaths:modules,bundle:true,platform:'browser',format:'iife',minify:true,legalComments:'linked',define:{'process.env.NODE_ENV':'"production"'},outfile:path.join(out,'vapi-web.js')});
const packages=['@vapi-ai/web','@daily-co/daily-js','events'];const versions={};let notices='Relay browser voice dependencies\n\n';
for(const name of packages){const packageFile=resolve(name+'/package.json');const folder=path.dirname(packageFile);const data=JSON.parse(fs.readFileSync(packageFile,'utf8'));versions[name]=data.version;notices+=name+' '+data.version+' · '+data.license+'\n';const license=fs.readdirSync(folder).find(n=>/^licen[sc]e(?:\.|$)/i.test(n));if(license)notices+=fs.readFileSync(path.join(folder,license),'utf8')+'\n\n'}
fs.writeFileSync(path.join(out,'VOICE-LICENSES.txt'),notices);
fs.writeFileSync(path.join(out,'voice-sdk-build.json'),JSON.stringify({packages:versions,sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(out,'vapi-web.js'))).digest('hex')},null,2));
console.log(JSON.stringify({packages:versions,bundle_bytes:fs.statSync(path.join(out,'vapi-web.js')).size}));

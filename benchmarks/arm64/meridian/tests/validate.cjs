// SPDX-License-Identifier: GPL-3.0-or-later
const validator=require('gltf-validator'),fs=require('node:fs');
(async ()=>{
 for (const name of process.argv.slice(2)){
  const report=await validator.validateBytes(fs.readFileSync(name),{uri:require('node:path').basename(name),maxIssues:100});
  const {numErrors,numWarnings,numInfos,numHints}=report.issues;
  console.log(JSON.stringify({file:name,numErrors,numWarnings,numInfos,numHints}));
  fs.writeFileSync(name+'.validation.json',JSON.stringify(report,null,2));
  if (numErrors || numWarnings) process.exitCode=1;
 }
})().catch(e=>{console.error(e);process.exitCode=1;});

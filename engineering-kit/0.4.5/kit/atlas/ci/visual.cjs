const path=require('node:path'),{frames,launch}=require('../render.cjs');
(async()=>{const b=await launch();try{
 const out=await frames(b,path.resolve(__dirname,'../index.html'));
 if(!out.positions.length||out.images[0].equals(out.images[1]))throw Error('empty or identical frames');
 console.log('neutral viewer OK');
}finally{await b.close()}})().catch(e=>{console.error(e.message);process.exitCode=1});
import fs from 'node:fs/promises';
import path from 'node:path';
import {Workbook,SpreadsheetFile} from '@oai/artifact-tool';
const [datafile,output]=process.argv.slice(2);
const data=JSON.parse(await fs.readFile(datafile,'utf8'));
const wb=Workbook.create();
const col=i=>{let t='';for(i++;i;i=Math.floor((i-1)/26))t=String.fromCharCode(65+(i-1)%26)+t;return t;};
const safe=v=>typeof v==='string'&&/^[=+@]/.test(v)?"'"+v:v;
for(let i=0;i<data.sheets.length;i++){
 const src=data.sheets[i],s=wb.worksheets.add(src.name);s.showGridLines=false;
 const start=i===0?4:1,end=start+src.rows.length,last=col(src.headers.length-1);
 const used=s.getRange(`A${start}:${last}${end}`);used.values=[src.headers,...src.rows].map(row=>row.map(safe));
 used.format={font:{name:'Arial',size:10,color:'#243B53'},verticalAlignment:'top',columnWidth:22,rowHeight:28};
 const table=s.tables.add(`A${start}:${last}${end}`,true,'BatchTable'+i);table.style='TableStyleMedium2';
 s.getRange(`A${start}:${last}${start}`).format={fill:'#243B53',font:{name:'Arial',size:10,color:'#FFFFFF',bold:true},rowHeight:40,wrapText:true,horizontalAlignment:'center',verticalAlignment:'center'};
 s.freezePanes.freezeRows(start);if(i>0)s.freezePanes.freezeColumns(2);
 if(i===0){s.getRange('A2').values=[['主表與九碼細表全量標註']];s.getRange('A2').format.font={name:'Arial',size:16,bold:true,color:'#243B53'};s.getRange(`A5:A${end}`).format.columnWidth=34;s.getRange(`B5:B${end}`).format.columnWidth=48;s.getRange(`C5:C${end}`).format.columnWidth=90;s.getRange(`A5:C${end}`).format.wrapText=true;s.getRange(`A5:C${end}`).format.rowHeight=45;s.freezePanes.unfreeze();}
 else if(src.name!=='主表_全量'){
  src.headers.forEach((h,j)=>{
   const range=s.getRange(`${col(j)}2:${col(j)}${end}`);
   range.format.wrapText=true;
   range.format.columnWidth=/原文|說明|原因|意見|修正/.test(h)?75:/範圍|理由|缺失|內容|備註|人工值/.test(h)?55:/SHA|相對路徑/.test(h)?42:24;
   if(/你的/.test(h))range.format.fill='#FFF9E8';
  });
  src.rows.forEach((row,n)=>{
   const lines=Math.max(2,...row.map((v,j)=>String(v??'').split(/\r\n|\r|\n/).reduce((a,b)=>a+Math.max(1,Math.ceil(b.length/(/原文/.test(src.headers[j])?40:30))),0)));
   s.getRange(`A${n+2}:${last}${n+2}`).format.rowHeight=Math.min(400,lines*14+16);
  });
 }
 if(src.name==='主表_全量'){
  s.getRange(`G2:G${end}`).format.columnWidth=55;s.getRange(`G2:H${end}`).format.wrapText=true;
  s.getRange(`I1:Q${end}`).format.columnWidth=16;s.getRange(`R2:R${end}`).format.columnWidth=24;
  s.getRange(`S2:S${end}`).format.columnWidth=22;s.getRange(`T2:T${end}`).format.columnWidth=18;
 }
 if(Number.isInteger(src.pdf_link_column)&&src.rows.length){
  const j=src.pdf_link_column,c=col(j),esc=v=>String(v).replaceAll('"','""');
  s.getRange(`${c}2:${c}${end}`).formulas=src.rows.map(row=>[row[j]?'=HYPERLINK("'+esc(row[j])+'","開啟PDF")':'']);
  s.getRange(`${c}2:${c}${end}`).format.font={name:'Arial',size:10,color:'#0563C1',underline:'single'};
 }
 const status=src.headers.indexOf('內容與引文檢核');
 if(status>=0)s.getRange(`${col(status)}2:${col(status)}${end}`).conditionalFormats.add('containsText',{text:'待確認',format:{fill:'#FFF3CD',font:{color:'#875400'}}});
 console.log(JSON.stringify({sheet:src.name,rows:src.rows.length}));
}
wb.recalculate();
const book=await SpreadsheetFile.exportXlsx(wb);await book.save(output);
const preview=await wb.render({sheetName:'主表_全量',range:'A1:H7',format:'png',scale:1});await fs.writeFile(path.join(path.dirname(output),'匯出預覽.png'),new Uint8Array(await preview.arrayBuffer()));
for(const src of data.sheets.filter(s=>/^R0[1-9]_細表$/.test(s.name))){
 const img=await wb.render({sheetName:src.name,range:`A1:${col(src.headers.length-1)}${Math.min(3,src.rows.length+1)}`,format:'png',scale:1});
 await fs.writeFile(path.join(path.dirname(output),src.name+'_預覽.png'),new Uint8Array(await img.arrayBuffer()));
}
console.log(JSON.stringify({output,exported:true}));

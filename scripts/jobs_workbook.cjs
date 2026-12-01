const fs = require('node:fs');
const { loadDependency } = require('./node_deps.cjs');

const BADGES = {
  good: { fill: '#e6f4ea', color: '#137333', bold: true },
  warn: { fill: '#fef7e0', color: '#b06000', bold: true },
  warn_soft: { fill: '#fef7e0', color: '#b06000', bold: false },
  bad: { fill: '#fce8e6', color: '#a50e0e', bold: true },
  bad_soft: { fill: '#fce8e6', color: '#a50e0e', bold: false },
  info: { fill: '#e8f0fe', color: '#1967d2', bold: true },
};

function badgeFor(header, value) {
  if (header === '岗位状态') {
    return ({ '官网已核实': 'good', '待核实': 'warn_soft', '已关闭': 'bad' })[value] || null;
  }
  if ((header === '排序分' || header === '匹配度') && typeof value === 'number') {
    if (value >= 80) return 'good';
    if (value < 50) return 'bad_soft';
  }
  if (header === '投递状态') {
    if (value === '邮件服务器已接受' || value === '已投递（手动）') return 'info';
    if (value === '待核对' || value === '发送结果待核对') return 'warn';
  }
  if (header === '类别') {
    if (['新增', '恢复在招', '确认在招'].includes(value)) return 'good';
    if (['即将截止', '待重试', '状态待复核', '在招待复核', '疑似重复', '截止日期变化'].includes(value)) return 'warn';
    if (value === '确认下线') return 'bad';
  }
  return null;
}

async function main() {
  const { Workbook, SpreadsheetFile } = loadDependency('@oai/artifact-tool');
  if (process.argv[2] === '--check') {
    console.log(JSON.stringify({ available: Boolean(Workbook && SpreadsheetFile) }));
    return;
  }
  const {sheets} = JSON.parse(fs.readFileSync(0, 'utf8'));
  const book = Workbook.create();
  for (const [name, {headers, widths, rows}] of Object.entries(sheets)) {
    const ws = book.worksheets.add(name);
    const matrix = [headers, ...rows];
    const range = ws.getRangeByIndexes(0, 0, matrix.length, headers.length);
    // The range API treats a leading equals sign as a formula unless escaped.
    range.values = matrix.map(row => row.map(value =>
      typeof value === 'string' && value.startsWith('=') ? "'" + value : value
    ));
    range.format.wrapText = true;
    range.format.verticalAlignment = 'top';
    for (let col=0; col<widths.length; col++) ws.getRangeByIndexes(0,col,matrix.length,1).format.columnWidth = widths[col];
    const header = ws.getRangeByIndexes(0,0,1,headers.length);
    header.format.fill = '#183848';
    header.format.font.color = '#ffffff';
    header.format.font.bold = true;
    header.format.rowHeight = 28;
    rows.forEach((row, i) => {
      const lineCount = Math.max(...row.map((cell,c) => String(cell).split('\n').reduce((sum,line) => {
        const units = Array.from(line).reduce((n,ch)=>n+(ch.charCodeAt(0)>255?2:1),0);
        return sum + Math.max(1,Math.ceil(units / Math.max(1,widths[c]-3)));
      },0)));
      const r = ws.getRangeByIndexes(i+1,0,1,headers.length);
      r.format.rowHeight = Math.min(409, Math.max(48,lineCount*17+12));
      if (i%2===0) r.format.fill = '#eef5f4';
      row.forEach((val, c) => {
        const key = badgeFor(headers[c], val);
        if (key) {
          const cell = ws.getRangeByIndexes(i+1, c, 1, 1);
          cell.format.fill = BADGES[key].fill;
          cell.format.font.color = BADGES[key].color;
          if (BADGES[key].bold) cell.format.font.bold = true;
        }
      });
    });
    ws.freezePanes.freezeRows(1);
    if (rows.length) ws.tables.add(range.address, true);
  }
  book.recalculate();
  if (process.argv[3]) {
    for (const name of Object.keys(sheets)) {
      const lastColumn = name === '本轮变化' ? 'H' : 'I';
      const range = 'A1:' + lastColumn + Math.min(3, sheets[name].rows.length + 1);
      const blob = await book.render({sheetName:name,range,scale:1,format:'png'});
      fs.writeFileSync(process.argv[3]+'-'+name+'.png',Buffer.from(await blob.arrayBuffer()));
    }
  }
  await (await SpreadsheetFile.exportXlsx(book)).save(process.argv[2]);
}
main().catch(e=>{
  const reason=e.message.split('\n')[0];
  if (process.argv[2] === '--check') console.log(JSON.stringify({ available:false, reason }));
  else { console.error(reason); process.exitCode=1; }
});

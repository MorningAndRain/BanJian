// 用官方解析器统计每个工程源码文件的记录数与类型分布（对拍用）。
// 用法：node count_types.js <easyeda-eprj3-skill 目录> <工程或夹具目录>... > official_counts.json
const fs = require('fs');
const path = require('path');

if (process.argv.length < 4) {
  console.error('用法：node count_types.js <easyeda-eprj3-skill 目录> <目录>...');
  process.exit(2);
}

const SKILL = path.resolve(process.argv[2]);
const { readRecords } = require(path.join(SKILL, 'scripts', 'lib', 'eprj3.js'));

function walk(dir, out) {
  for (const name of fs.readdirSync(dir).sort()) {
    const full = path.join(dir, name);
    if (fs.statSync(full).isDirectory()) walk(full, out);
    else if (/\.(epcb2|esch2|ecfg|evar)$/.test(name)) out.push(full);
  }
  return out;
}

const result = {};
for (const root of process.argv.slice(3)) {
  for (const file of walk(root, [])) {
    const records = readRecords(file);
    const perType = {};
    const winners = new Map();
    for (const r of records) {
      perType[r.type] = (perType[r.type] || 0) + 1;
      const key = r.type + '|' + r.id;
      const ticket = typeof r.ticket === 'number' ? r.ticket : -1;
      const client = r.head.client || '';
      const deleted = !r.body || !Object.keys(r.body).length;
      const cur = winners.get(key);
      if (!cur || ticket > cur.ticket || (ticket === cur.ticket && client > cur.client)) {
        winners.set(key, { ticket, client, deleted });
      }
    }
    const livePerType = {};
    for (const [key, win] of winners) {
      if (win.deleted) continue;
      const type = key.slice(0, key.indexOf('|'));
      livePerType[type] = (livePerType[type] || 0) + 1;
    }
    result[file.replace(/\\/g, '/')] = {
      total: records.length,
      live: [...winners.values()].filter((w) => !w.deleted).length,
      perType,
      livePerType,
      // 逐条序列：对拍时比这一项，才算"看到的是同一个文件"
      sequence: records.map((r) => [r.type, r.id, r.body && Object.keys(r.body).length ? r.body : {}]),
    };
  }
}

process.stdout.write(JSON.stringify(result, null, 1));

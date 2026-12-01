// Read rendered job pages. Authentication is performed by the user in the site's own window.
const fs = require('node:fs');
const path = require('node:path');
const { loadDependency } = require('./node_deps.cjs');
const args = process.argv.slice(2);
const systemChrome = process.platform === 'darwin' && fs.existsSync('/Applications/Google Chrome.app');
let chromium;
try {
  ({ chromium } = loadDependency('playwright'));
} catch {
  console.log(JSON.stringify({available:false,status:'unavailable',reason:'缺少或无法加载 Playwright。请检查本机 Node 模块。',jobs:[]}));
  return;
}
if (args[0] === '--check') {
  const available = systemChrome || fs.existsSync(chromium.executablePath());
  console.log(JSON.stringify(available ? {available} : {available,reason:'缺少 Chromium。请为当前 Playwright 安装 Chromium。'}));
  return;
}
const batchMode = args[0] === '--batch';
const [site, rawKeywords, profile, mode, rawLimit = '4', rawCity = ''] = batchMode ? args.slice(1) : args;
const keywords = batchMode ? JSON.parse(rawKeywords || '[]') : [rawKeywords];
const limit = Number(rawLimit);
const city = (rawCity || '').trim();
if (!['boss','shixiseng'].includes(site) || !Array.isArray(keywords) || !keywords.length ||
    keywords.some(k => typeof k !== 'string' || !k.trim()) ||
    !/^[\w-]+$/.test(profile) || !Number.isSafeInteger(limit) || limit < 1)
  throw Error('Invalid search arguments');
const boss = site === 'boss';
const domain = boss ? 'zhipin.com' : 'shixiseng.com';
const BOSS_CITIES = {
  '全国': '100010000', '北京': '101010100', '上海': '101020100', '广州': '101280100',
  '深圳': '101280600', '杭州': '101210100', '南京': '101190100', '成都': '101270100',
  '武汉': '101200100', '苏州': '101190400', '西安': '101110100', '天津': '101030100',
  '重庆': '101040100', '厦门': '101230200', '长沙': '101250100',
};
function searchUrl(keyword) {
  if (boss) {
    const normalized = city.replace(/市$/, '');
    const code = BOSS_CITIES[normalized] || '100010000';
    return `https://www.zhipin.com/web/geek/job?city=${code}&query=${encodeURIComponent(keyword)}`;
  }
  const cityParam = city ? `&city=${encodeURIComponent(city)}` : '';
  return `https://www.shixiseng.com/interns?keyword=${encodeURIComponent(keyword)}${cityParam}`;
}
function fallbackQuery(keyword) {
  const prefix = boss ? 'site:zhipin.com/job_detail/ ' : 'site:shixiseng.com/intern/ ';
  return prefix + (city ? `${keyword} ${city}` : keyword);
}
const detail = boss ? 'a[href*="/job_detail/"][href*=".html"]' : 'a[href*="/intern/inn_"]';
const workspace = process.env.JOBDEVELOP_WORKSPACE || path.join(__dirname,'..');
const directory = path.join(workspace,'.runtime','profiles',profile,'browser',site);
fs.mkdirSync(directory,{recursive:true,mode:0o700});
let context;
let contextVisible = null;
const deadline = Date.now() + (batchMode ? Math.min(310000, 150000 + keywords.length * 45000) : 210000);
async function ensureContext(visible) {
  if (context && contextVisible === visible) return context;
  if (context) await context.close();
  context = await chromium.launchPersistentContext(directory,{headless:!visible, ...(systemChrome ? {channel:'chrome'} : {})});
  contextVisible = visible;
  return context;
}
async function navigate(visible, address) {
  await ensureContext(visible);
  const page = context.pages()[0] || await context.newPage();
  await page.goto(address,{waitUntil:'domcontentloaded',timeout:30000});
  return page;
}
async function searchOne(keyword) {
  const target = searchUrl(keyword);
  const fb = fallbackQuery(keyword);
  let page = await navigate(Boolean(contextVisible), target);
  let hasJobs = await page.locator(detail).first().waitFor({timeout:9500}).then(()=>true,()=>false);
  if (!hasJobs) {
    const text = await page.locator('body').innerText({timeout:5000});
    const gate = /登录后|扫码登录|请.{0,4}登录|安全验证|访问验证|安全检查|验证后|登录后查看|登录.{0,12}职位|请完成验证/.test(text) || /passport|login|verify|security/.test(page.url()) || (boss && /登录/.test(text));
    if (gate && mode==='interactive') {
      console.error('请在弹出的网站窗口内完成登录或验证。完成后程序会继续搜索。');
      page = await navigate(true, target);
      const waitUntil=Math.min(deadline,Date.now()+180000);
      while (Date.now()<waitUntil) {
        if (await page.locator(detail).count()) {hasJobs=true;break;}
        if (new URL(page.url()).pathname==='/' && new URL(page.url()).hostname.endsWith(domain))
          await page.goto(target,{waitUntil:'domcontentloaded'});
        await page.waitForTimeout(1000);
      }
    }
    if (!hasJobs) return {site,keyword,status:gate?'login_required':'no_readable_list',jobs:[],fallback_query:fb};
  }
  const urls = await page.locator(detail).evaluateAll(as=>as.map(a=>a.href));
  const jobs=[];
  const detailErrors=[];
  let detailGate=false;
  for (const link of [...new Set(urls)].slice(0,limit)) {
    if (Date.now()>=deadline) break;
    const url=new URL(link);
    if (url.hostname!==domain && !url.hostname.endsWith('.'+domain)) continue;
    let tab=await context.newPage();
    try {
      await tab.goto(url.href,{waitUntil:'domcontentloaded',timeout:20000});
      if (/passport|login|verify|security/.test(new URL(tab.url()).pathname)) {
        detailGate=true;
        if (mode!=='interactive') break;
        console.error('请在 BOSS 或实习僧的官方窗口内完成本条职位的登录验证。');
        tab=await navigate(true,url.href);
      }
      const body=tab.locator(boss?'.job-sec-text,.job-detail-desc':'.job_detail,.job-duty,.job_til + div').first();
      await body.waitFor({timeout:detailGate && mode==='interactive'?Math.max(1000,Math.min(180000,deadline-Date.now())):6000});
      const jd=(await body.innerText()).trim();
      if (jd.length<30) continue;
      const title=(await tab.locator('h1,.new_job_name,.job-name').first().textContent({timeout:2000})).trim();
      const publicUrl=new URL(tab.url());publicUrl.search='';publicUrl.hash='';
      const text=(await tab.locator('body').innerText()).slice(0,13000);
      jobs.push({title,url:publicUrl.href,jd,visible_page:text});
    } catch (error) {
      detailErrors.push(browserError(error));
      if (detailGate) break;
    }
    finally {if (tab && !tab.isClosed()) await tab.close().catch(()=>{});}
  }
  return {site,keyword,status:jobs.length?'details_read':detailGate?'login_required':'list_only',list_count:urls.length,jobs,detail_errors:detailErrors.length,detail_error_reasons:[...new Set(detailErrors)],fallback_query:fb};
}
async function runAll() {
  if (!batchMode) return await searchOne(keywords[0]);
  const queries = [];
  for (const kw of keywords) {
    if (Date.now() >= deadline) {
      queries.push({site,keyword:kw,status:'unavailable',reason:'多关键词检索超出总时间预算。',jobs:[],fallback_query:fallbackQuery(kw)});
      continue;
    }
    try {
      queries.push(await searchOne(kw));
    } catch (error) {
      queries.push({site,keyword:kw,status:'unavailable',reason:browserError(error),jobs:[],fallback_query:fallbackQuery(kw)});
    }
  }
  return {site,queries};
}
function browserError(error) {
  const message = error.message;
  if (/Executable doesn't exist|distribution.*not found/.test(message)) return '未安装当前 Playwright 所需的浏览器。';
  if (/Timeout|TIMED_OUT/.test(message)) return '浏览器打开页面或读取正文超时。';
  if (/ERR_NAME_NOT_RESOLVED/.test(message)) return '招聘站域名无法解析。';
  if (/ERR_CONNECTION|ERR_PROXY/.test(message)) return '无法连接招聘站。';
  if (/profile.*in use|SingletonLock/i.test(message)) return '本档案的招聘站浏览器会话正在使用。';
  return '浏览器启动或读取招聘站页面失败。';
}
runAll().then(x=>console.log(JSON.stringify(x))).catch(error=>{
  console.log(JSON.stringify({site,status:'unavailable',reason:browserError(error),jobs:[],fallback_query:fallbackQuery(keywords[0])}));
}).finally(async()=>{if(context) await context.close();});

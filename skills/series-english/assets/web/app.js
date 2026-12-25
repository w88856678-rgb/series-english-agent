const $ = id => document.getElementById(id);
const progress = SeriesProgress.openStore(() => window.localStorage);
let catalog, ci = 0, wi = 0, hidden = false, loop = false, generation = 0, timer, speaking;
// Speech is optional. Some browsers expose the API but deny access to it.
let synth;
try { synth = window.speechSynthesis; } catch { synth = null; }
const current = () => catalog.courses[ci];
const word = () => current().words[wi];
const key = (c = current(), w = word()) => `${c.id}::${w.key}`;
function report(message) { $('error').textContent = message; $('error').hidden = !message; }
let pendingRead = null;
function cancelPendingRead() {
  if (!pendingRead) return;
  pendingRead = null;
  $('restore-note').textContent = '读取期间已切换课程或修改进度。请重新选择备份。';
}
function episodeLabel(c) {
  return [c.series || c.seriesId, 'S' + String(c.season).padStart(2,'0') +
    'E' + String(c.episode).padStart(2,'0'), c.title].join(' · ');
}
function mark(status) {
  const old = progress.records[key()], now = Date.now();
  const streak = status === 'known' ? Math.min((old?.streak || 0) + 1, 100) : 0;
  const delay = [0,1,3,7,14,30][Math.min(streak,5)];
  const due = status === 'review' ? now : now + delay * 86400000;
  try {
    const saved = progress.mark(key(), {status, streak, updatedAt:now, due});
    cancelPendingRead();
    $('save-status').textContent = saved ? '进度已保存在此浏览器' : '这次标记仅在本页生效，请先导出进度备份。';
  } catch (err) {
    $('save-status').textContent = err.message;
    return;
  }
  render();
}
function dueWords() {
  return catalog.courses.flatMap((c,cidx) => c.words.flatMap((w,widx) => {
    const r = progress.records[key(c,w)];
    return r && (r.status === 'review' || r.due <= Date.now()) ? [{ci:cidx,wi:widx}] : [];
  }));
}
function stop() {
  generation++;
  clearTimeout(timer);
  loop = false;
  const active = speaking;
  speaking = null;
  $('play-status').textContent = '';
  $('auto').textContent = '♫ 连续跟读';
  if (active) {
    try { synth?.cancel(); } catch { report('设备未能停止朗读，仍可继续文字练习。'); }
  }
}

function englishVoices() {
  try {
    return (synth?.getVoices() || []).filter(v => /^en(?:-|_)/i.test(v.lang));
  } catch {
    return [];
  }
}
function voices() {
  const selected = $('voice').value;
  const list = englishVoices();
  $('voice').replaceChildren();
  for (const v of list) { const option = document.createElement('option'); option.value = v.voiceURI; option.textContent = `${v.name} · ${v.lang}`; $('voice').append(option); }
  if (list.some(v => v.voiceURI === selected)) $('voice').value = selected;
  else { const preferred = list.find(v => /Samantha|Google US English|Aria|Jenny/i.test(v.name) && /^en-US$/i.test(v.lang)) || list.find(v => v.default && /^en-US$/i.test(v.lang)) || list.find(v => /^en-US$/i.test(v.lang)); if (preferred) $('voice').value = preferred.voiceURI; }
  if (!list.length) { const o = document.createElement('option'); o.textContent = '暂无英语语音'; $('voice').append(o); }
}
function play(kind, continuous = false) {
  if (!continuous) stop();
  try {
    playWithVoice(kind, continuous);
  } catch {
    stop();
    report('设备未能开始朗读，请重试或继续文字练习。');
  }
}

function playWithVoice(kind, continuous) {
  const selected = englishVoices().find(v => v.voiceURI === $('voice').value);
  if (!synth || !selected) { stop(); report('当前浏览器没有可用英语语音。请安装系统英语声音，或换用支持语音的浏览器。'); return; }
  report('');
  const token = generation;
  const u = new SpeechSynthesisUtterance(word()[kind]);
  u.voice = selected; u.lang = selected.lang; u.rate = Number($('rate').value);
  speaking = u; $('play-status').textContent = '正在播放…';
  u.onend = () => {
    if (token !== generation || speaking !== u) return;
    $('play-status').textContent = ''; speaking = null;
    if (continuous && loop) timer = setTimeout(() => {
      if (token !== generation) return;
      if (kind === 'term') play('sentence',true);
      else if (wi + 1 < current().words.length) { wi++; render(); play('term',true); }
      else stop();
    }, kind === 'term' ? 400 : 2400);
  };
  u.onerror = () => { if (token === generation && speaking === u) { stop(); report('发音未完成，请重新播放。'); } };
  synth.speak(u);
}
function choose(c,w) {
  if (ci !== c) cancelPendingRead();
  stop();
  ci = c;
  wi = w;
  hidden = false;
  report('');
  render();
}
function render() {
  const c = current(), w = word();
  $('course').value = String(ci);
  $('series').textContent = c.series; $('title').textContent = c.title;
  $('eyebrow').textContent = `${c.seriesId.toUpperCase()} / S${String(c.season).padStart(2,'0')} E${String(c.episode).padStart(2,'0')}`;
  const repeats = c.words.filter(x=>x.review).length;
  $('summary').textContent = `${c.words.length} 个表达 · ${c.words.length-repeats} 个新词 · ${repeats} 个复习词`;
  $('position').textContent = `EXPRESSION ${String(wi+1).padStart(2,'0')} / ${c.words.length}`;
  const first = catalog.courses.find(x=>x.id===w.firstEpisode);
  $('repeat').textContent = w.review ? `复习词 · 首次收录 S${first?.season}E${first?.episode}` : '本剧新词';
  for (const name of ['term','sentence']) $(name).textContent = w[name];
  $('ipa').textContent = `/${w.ipa}/`;
  for (const name of ['meaning','translation','tip']) $(name).textContent = hidden ? '中文已隐藏，试着回忆一下' : w[name];
  $('hide').textContent = hidden ? '◉ 显示中文' : '◉ 隐藏中文'; $('hide').setAttribute('aria-pressed',String(hidden));
  $('prev').disabled = wi===0; $('next').disabled = wi===c.words.length-1;
  for (const s of ['review','known']) $(s).setAttribute('aria-pressed',String(progress.records[key()]?.status===s));
  $('source').textContent = `来源：${c.source}。复习标记按已导入课程的季、集顺序计算，例句为原创。`;
  const count = c.words.filter(x=>progress.records[key(c,x)]?.status==='known').length;
  $('count').textContent = `${count} / ${c.words.length} 已掌握`;
  $('words').replaceChildren();
  c.words.forEach((x,i)=> { const b=document.createElement('button'); b.className=i===wi?'active':''; b.textContent=`${String(i+1).padStart(2,'0')}  ${x.term}`; if(x.review){const s=document.createElement('small');s.textContent='复习';b.append(s);}b.onclick=()=>choose(ci,i);$('words').append(b); });
  const due=dueWords(); $('due').textContent=`当前有 ${due.length} 个待复习或已到复习时间的表达。`; $('due-next').disabled=!due.length;
  $('due-next').textContent = due.some(item=>item.ci===ci&&item.wi===wi) && due.length>1 ?
    '下一条复习 →' : '开始复习 →';
}
// File contents are parsed locally and live only for the lifetime of the preview.
function bindRestore() {
  const fileInput = $('import');
  const dialog = $('restore-dialog');
  const confirm = $('restore-confirm');
  const addOnly = $('add-only');
  const onlyHere = $('only-here');
  const size = window.matchMedia('(max-width: 550px)').matches ? 2 : 3;
  const labels = new Map();
  for (const course of catalog.courses) {
    for (const item of course.words) {
      labels.set(key(course, item), episodeLabel(course) + ' / ' + item.term);
    }
  }
  let raw = null, plan = null, offset = 0;

  function status(label, value) {
    const cell = document.createElement('span');
    const name = document.createElement('b');
    name.textContent = label;
    cell.append(name);
    if (!value) {
      cell.append('无记录');
    } else {
      const kind = value.status === 'known' ? '已掌握' : '待复习';
      cell.append(kind + '，连续 ' + value.streak + ' 次');
      const date = document.createElement('small');
      date.textContent = '更新于 ' + new Date(value.updatedAt).toLocaleString('zh-CN') +
        '，复习日 ' + new Date(value.due).toLocaleDateString('zh-CN');
      cell.append(date);
    }
    return cell;
  }

  function showPage() {
    const rows = $('restore-changes');
    rows.replaceChildren();
    for (const item of plan.changes.slice(offset, offset + size)) {
      const row = document.createElement('li');
      const title = document.createElement('strong');
      const action = {added:'新增', updated:'更新', kept:'保留本机'}[item.action];
      title.textContent = action + '　' + (labels.get(item.key) || '当前课程库外的记录');
      row.append(title, status('本机',item.before),status('备份',item.candidate));
      rows.append(row);
    }
    $('restore-pages').hidden = plan.changes.length <= size;
    $('restore-back').disabled = offset === 0;
    $('restore-next').disabled = offset + size >= plan.changes.length;
    $('restore-page').textContent = (offset / size + 1) + ' / ' + Math.ceil(plan.changes.length / size);
    dialog.scrollTop = 0;
  }

  function preview() {
    $('restore-scope').textContent = episodeLabel(current());
    const scope=onlyHere.checked ? new Set(current().words.map(w=>key(current(),w))) : null;
    plan = progress.preview(raw, addOnly.checked, scope);
    offset = 0;
    const count = plan.added + plan.updated;
    const outside = plan.changes.filter(row => !labels.has(row.key) && row.action !== 'kept').length;
    $('restore-total').textContent = '现有 ' + Object.keys(progress.records).length + ' 条，合并后 ' + plan.total + ' 条';
    $('restore-counts').textContent = '新增 ' + plan.added + '　更新 ' + plan.updated +
      '　保留本机 ' + plan.kept + '　相同 ' + plan.unchanged + (plan.skipped?'　范围外跳过 '+plan.skipped:'');
    $('restore-outside').textContent = outside ?
      '其中 ' + outside + ' 条属于其他课程，保留到对应课程可用时再显示。' : '';
    const limitHelp = onlyHere.checked ? '请先缩小备份范围。' : '可尝试仅合并当前这一集。';
    $('restore-error').textContent = !progress.readable ?
      '无法读取本机保存的进度。请先导出本页记录，不会覆盖原数据。' :
      plan.capacityError ? plan.capacityError + limitHelp : '';
    confirm.disabled = !count || !progress.readable || Boolean(plan.capacityError);
    confirm.textContent = plan.capacityError ? '超过合并上限' : count ? '确认合并 ' + count + ' 条' : '无需合并';
    showPage();
  }

  function reset() {
    raw = null;
    plan = null;
    addOnly.checked = false;
    onlyHere.checked = false;
    $('restore-changes').replaceChildren();
    $('restore-scope').textContent = '';
    $('restore-error').textContent = '';
    fileInput.value = '';
  }

  $('restore-back').onclick = () => { offset -= size; showPage(); };
  $('restore-next').onclick = () => { offset += size; showPage(); };
  onlyHere.onchange = addOnly.onchange = preview;
  dialog.onclose = reset;
  $('restore-cancel').onclick = () => dialog.close();
  confirm.onclick = () => {
    if (!plan || confirm.disabled) return;
    try {
      progress.apply(plan);
    } catch (err) {
      $('restore-error').textContent = err.message;
      return;
    }
    const applied = plan.added + plan.updated;
    dialog.close();
    render();
    $('save-status').textContent = '已合并并保存 ' + applied + ' 条记录';
    $('restore-note').textContent = '恢复完成。已写入 ' + applied + ' 条记录。';
  };

  fileInput.onchange = async () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    const ticket = {};
    pendingRead = ticket;
    fileInput.value = '';
    stop();
    $('restore-note').textContent = '正在本地检查备份…';
    try {
      if (file.size > SeriesProgress.maxBytes) throw Error('进度文件超过 10 MB。');
      let decoded;
      try {
        decoded = new TextDecoder('utf-8', {fatal:true}).decode(await file.arrayBuffer());
      } catch {
        throw Error('请检查文件是否可读并使用 UTF-8 编码。');
      }
      if (ticket !== pendingRead) return;
      raw = decoded;
      preview();
      $('restore-note').textContent = '';
      dialog.showModal();
    } catch (err) {
      if (ticket !== pendingRead) return;
      reset();
      $('restore-note').textContent = err.message + ' 本机进度未更改。';
    } finally {
      if (ticket === pendingRead) pendingRead = null;
    }
  };
}

async function boot() {
  if (location.protocol === 'file:') {
    $('title').textContent='请从学习网址打开';
    report('直接双击 HTML 无法加载课程。请先启动课程库，再打开 http://127.0.0.1:8765/。具体启动方法见项目 README。');
    document.querySelectorAll('button,select,input').forEach(e=>e.disabled=true);
    $('card').hidden=true;
    return;
  }
  try {
    const response=await fetch('./catalog.json'); if(!response.ok) throw Error('课程库读取失败');
    catalog = {courses: SeriesProgress.parseCourses(await response.text())};
    if(!catalog.courses?.length){$('title').textContent='你的下一集，从这里开始';report('课程库还没有课程。请让学习 Agent 导入字幕并添加课程，或使用 --demo 创建示例库。');document.querySelectorAll('button,select').forEach(e=>e.disabled=true);$('card').hidden=true;return;}
    if (!progress.readable) $('save-status').textContent='原进度无法读取，已暂停覆盖。请导出本页记录。';
    catalog.courses.forEach((c,i)=>{const o=document.createElement('option');o.value=i;o.textContent=episodeLabel(c);$('course').append(o);});
    $('course').onchange=()=>choose(Number($('course').value),0);
    $('hide').onclick=()=>{hidden=!hidden;render();};
    $('prev').onclick=()=>choose(ci,wi-1); $('next').onclick=()=>choose(ci,wi+1);
    $('known').onclick=()=>mark('known'); $('review').onclick=()=>mark('review');
    $('speak-term').onclick=()=>play('term'); $('speak-sentence').onclick=()=>play('sentence');
    $('auto').onclick=()=>{if(loop){stop();return;}stop();loop=true;$('auto').textContent='Ⅱ 停止跟读';play('term',true);};
    $('voice').onchange=stop; $('rate').onchange=stop;
    $('due-next').onclick=()=>{const due=dueWords();const p=SeriesProgress.nextDue(due,ci,wi);if(p)choose(p.ci,p.wi);};
    $('export').onclick = () => {
      let text;
      try {
        text = SeriesProgress.serialize(progress.records);
      } catch (err) {
        $('save-status').textContent = err.message;
        return;
      }
      const url = URL.createObjectURL(new Blob([text], {type:'application/json'}));
      const a = document.createElement('a');
      a.href = url;
      a.download = 'series-english-progress.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
    bindRestore();
    render();
    window.addEventListener('pagehide',stop);
    voices();
    try { synth?.addEventListener('voiceschanged', voices); } catch {
      // Static voice lists can still work when change notifications are unavailable.
    }
  } catch (err) {
    $('title').textContent = '课程未能加载';
    $('card').hidden = true;
    document.querySelectorAll('button,select,input').forEach(e => e.disabled = true);
    report('无法打开课程。' + err.message + ' 请检查课程库，然后刷新重试。');
  }
}
boot();

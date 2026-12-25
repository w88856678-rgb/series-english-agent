'use strict';

// No DOM or network access here. Only a confirmed restore may replace the saved snapshot.
const SeriesProgress = (() => {
  const storageKey = 'series-english-progress-v1';
  const maxRecords = 50000;
  const time = value => Number.isSafeInteger(value) && value >= 0 && value <= 8640000000000000;

  const maxBytes = 10000000;

  function checkedRecord(key, row) {
    if (typeof key !== 'string') throw Error('请检查课程编号。');
    const split = key.indexOf('::');
    // Python counts Unicode code points rather than UTF-16 code units.
    if (split < 1 || !key.slice(0, split).trim() || !key.slice(split + 2).trim() ||
        key.length > 1200 || (key.length > 600 && Array.from(key).length > 600) ||
        !row || !['known', 'review'].includes(row.status) ||
        !time(row.due) || !time(row.updatedAt) || !Number.isInteger(row.streak) ||
        row.streak < 0 || row.streak > 100) {
      throw Error('存在无效的学习记录，未应用任何改动。');
    }
    return {status:row.status, due:row.due, streak:row.streak, updatedAt:row.updatedAt};
  }

  function serialize(records) {
    if (Object.keys(records).length > maxRecords)
      throw Error('合并后记录超过 50000 条，原进度已保留。');
    const text = JSON.stringify({schemaVersion:1, records});
    if (text.length > maxBytes / 3 && new TextEncoder().encode(text).length > maxBytes)
      throw Error('保存后备份将超过 10 MB，原进度已保留。');
    return text;
  }

  // JSON.parse keeps the last occurrence of a repeated key. Once it has
  // validated the syntax, check the original key tokens in each object.
  function checkUniqueKeys(source, message = '备份包含重复字段或进度编号，请核对原文件。') {
    const objects = [];
    for (let i = 0; i < source.length; i++) {
      if (source[i] === '{') objects.push(null);
      else if (source[i] === '}') objects.pop();
      else if (source[i] === '"') {
        const start = i;
        for (i++; i < source.length && source[i] !== '"'; i++) {
          if (source[i] === '\\') i++;
        }
        let next = i + 1;
        while (next < source.length && /\s/.test(source[next])) next++;
        if (source[next] !== ':') continue;
        const key = JSON.parse(source.slice(start, i + 1));
        const keys = objects[objects.length - 1] ??= new Set();
        if (keys.has(key)) throw Error(message);
        keys.add(key);
      }
    }
  }

  // Preserve series order, but always visit episodes in season/episode order.
  function parseCourses(raw) {
    let data;
    try { data = JSON.parse(raw.replace(/^\uFEFF/, '')); }
    catch { throw Error('课程文件无法解析，请核对 JSON 格式。'); }
    if (!Array.isArray(data?.courses)) throw Error('课程库结构无效。');
    checkUniqueKeys(raw, '课程文件包含重复字段。');
    const groups = new Map(), ids = new Set();
    const text = value => typeof value === 'string' && value.trim().length > 0;
    const number = value => Number.isInteger(value) && value >= 1 && value <= 999;
    for (const [i, course] of data.courses.entries()) {
      if (!text(course?.id) || course.id.includes('::') || !text(course.seriesId) ||
          !number(course.season) || !number(course.episode) ||
          !Array.isArray(course.words) || !course.words.length) {
        throw Error('第 ' + (i+1) + ' 集的编号、季集或词条列表无效。');
      }
      if (ids.has(course.id)) throw Error('第 ' + (i+1) + ' 集的课程编号重复，无法区分进度。');
      ids.add(course.id);
      if (!groups.has(course.seriesId)) groups.set(course.seriesId, groups.size);
      const keys = new Set();
      for (const [j, item] of course.words.entries()) {
        if (!text(item?.key) || Array.from(course.id + '::' + item.key).length > 600 || keys.has(item.key))
          throw Error('第 ' + (i+1) + ' 集第 ' + (j+1) + ' 条的进度编号无效或重复。');
        keys.add(item.key);
      }
    }
    return data.courses.sort((a,b) => groups.get(a.seriesId) - groups.get(b.seriesId) ||
      a.season - b.season || a.episode - b.episode);
  }

  function parseProgress(raw) {
    let data;
    try {
      data = JSON.parse(raw.replace(/^\uFEFF/, ''));
    } catch {
      throw Error('文件无法解析，请选择导出的 JSON 进度文件。');
    }
    if (data?.schemaVersion !== 1 || !data.records ||
        typeof data.records !== 'object' || Array.isArray(data.records)) {
      throw Error('进度格式或版本不匹配。');
    }
    checkUniqueKeys(raw);
    const pairs = Object.entries(data.records);
    if (pairs.length > maxRecords) throw Error('进度记录超过上限。');
    const out = Object.create(null);
    for (const [key, row] of pairs) out[key] = checkedRecord(key, row);
    return out;
  }

  function mergePlan(local, incoming, addOnly = false) {
    const next = Object.assign(Object.create(null), local);
    const changes = [];
    let added = 0, updated = 0, unchanged = 0, kept = 0;
    for (const [key, candidate] of Object.entries(incoming)) {
      const before = local[key];
      if (before && before.status === candidate.status && before.streak === candidate.streak &&
          before.due === candidate.due && before.updatedAt === candidate.updatedAt) {
        unchanged++;
        continue;
      }
      if (before && (addOnly || before.updatedAt >= candidate.updatedAt)) {
        kept++;
        changes.push({key, before, candidate, after:before, action:'kept'});
      } else {
        if (before) updated++;
        else added++;
        next[key] = candidate;
        changes.push({key, before, candidate, after:candidate, action:before ? 'updated' : 'added'});
      }
    }
    const total = Object.keys(next).length;
    return {base:local, next, changes, total, added, updated, unchanged, kept};
  }

  function openStore(getStorage) {
    let saved, readable = false, records = Object.create(null);
    try {
      saved = getStorage().getItem(storageKey);
      if (saved !== null) records = parseProgress(saved);
      readable = true;
    } catch {
      // Preserve inaccessible or damaged data. The learner can still export this session.
    }

    function write(payload) {
      if (!readable) throw Error('无法读取原进度，已暂停覆盖。请先导出本页进度。');
      let storage, current;
      try {
        storage = getStorage();
        current = storage.getItem(storageKey);
      } catch {
        throw Error('无法读取浏览器存储，原进度未改动。');
      }
      if (saved !== current) throw Error('另一页面的记录有变化。请先导出本页进度，再刷新并重新预览。');
      try {
        storage.setItem(storageKey, payload);
      } catch {
        throw Error('无法保存进度，请检查浏览器存储权限和剩余空间。');
      }
      saved = payload;
    }

    return {
      readable,
      get records() { return records; },
      mark(key, value) {
        if (!Object.prototype.hasOwnProperty.call(records, key) && Object.keys(records).length >= maxRecords)
          throw Error('进度已达 50000 条，本次未新增。可以更新已有记录，请先导出备份。');
        const next = Object.assign(Object.create(null), records, {[key]:checkedRecord(key, value)});
        const payload = serialize(next);
        // Valid progress remains exportable even if storage is unavailable.
        records = next;
        try { write(payload); return true; }
        catch { return false; }
      },
      preview(raw, addOnly, currentKeys = null) {
        const incoming = parseProgress(raw);
        const keys = Object.keys(incoming);
        let skipped = 0;
        if (currentKeys) {
          for (const key of keys) {
            if (currentKeys.has(key)) continue;
            delete incoming[key];
            skipped++;
          }
        }
        const plan = mergePlan(records, incoming, addOnly);
        // A valid backup may not fit together with the current library. Keep
        // the preview available so the learner can narrow the scope.
        let capacityError = '';
        try { serialize(plan.next); }
        catch (error) { capacityError = error.message; }
        return {...plan, skipped, capacityError};
      },
      apply(plan) {
        if (records !== plan.base) throw Error('本页记录有变化，请重新预览。');
        if (!plan.added && !plan.updated) return;
        write(serialize(plan.next));
        records = plan.next;
      },
    };
  }
  function nextDue(due, courseIndex, wordIndex) {
    if (!due.length) return null;
    // due is in the same course and word order as the two selectors.
    return due.find(item => item.ci > courseIndex ||
      (item.ci === courseIndex && item.wi > wordIndex)) || due[0];
  }

  return {openStore, parseCourses, parseProgress, mergePlan, nextDue, serialize, maxBytes};
})();
if (typeof module !== 'undefined' && module.exports) module.exports = SeriesProgress;

const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname, '../gas/Code.gs'), 'utf8');
const clockTrigger = (name, id) => ({
  getHandlerFunction: () => name,
  getEventType: () => 'CLOCK',
  getUniqueId: () => id
});
const legacyNoon = clockTrigger('runNoonSchedule', 'legacy-noon');
const morning = clockTrigger('runMorningSchedule', 'existing-morning');
const evening = clockTrigger('runEveningSchedule', 'existing-evening');
const triggers = [legacyNoon, morning, evening];
const userProps = new Map([['NOON_TRIGGER_Asia/Taipei_11:30', 'legacy-noon']]);
let nextId = 0;
const context = vm.createContext({
  console,
  LockService: {getScriptLock: () => ({waitLock() {}, releaseLock() {}})},
  ScriptApp: {
    EventType: {CLOCK: 'CLOCK'},
    getProjectTriggers: () => triggers,
    deleteTrigger: trigger => triggers.splice(triggers.indexOf(trigger), 1),
    newTrigger(name) {
      return {
        timeBased() { return this; },
        everyDays(n) { assert.equal(n, 1); return this; },
        atHour(n) { assert.equal(n, {runMorningSchedule:6, runNoonSchedule:11, runEveningSchedule:17}[name]); return this; },
        nearMinute(n) { assert.equal(n, name === 'runMorningSchedule' ? 0 : 30); return this; },
        inTimezone(tz) { assert.equal(tz, 'Asia/Taipei'); return this; },
        create() {
          const t = clockTrigger(name, String(++nextId));
          triggers.push(t);
          return t;
        }
      };
    }
  },
  PropertiesService: {
    getUserProperties: () => ({getProperty: key => userProps.get(key), setProperty: (key, value) => userProps.set(key, value)}),
    getScriptProperties: () => ({
      getProperty: key => key.startsWith('GITHUB_TOKEN_') ? 'fixture' : null,
      setProperty() {}
    })
  },
  UrlFetchApp: {fetch(url, options) {
    assert.equal(options.method, 'post');
    context.payload = JSON.parse(options.payload);
    return {getResponseCode: () => 200, getContentText: () => '{"workflow_run_id":123}'};
  }}
});
vm.runInContext(source, context);
assert.equal(vm.runInContext('PROJECTS.FR', context), undefined);
context.executeScheduleSlot_ = (time, projects) => time + ' ' + projects.map(p => p.key).join();
assert.equal(context.runMorningSchedule(), '06:00 CTEE,FRT');
assert.equal(context.runMorningSchedule(), '06:00 CTEE,FRT');
assert.deepEqual(triggers.map(t => t.getUniqueId()), ['existing-morning', 'existing-evening', '1']);
assert.equal(context.runNoonSchedule(), '11:30 FRT');
assert.equal(context.runEveningSchedule(), '17:30 FRT');
const repaired = context.repairNoonTrigger();
assert.equal(repaired.installed, true);
assert.equal(repaired.time, '11:30');
assert.equal(repaired.timezone, 'Asia/Taipei');
assert.equal(nextId, 1);
triggers.pop();
assert.equal(context.runEveningSchedule(), '17:30 FRT');
assert.deepEqual(triggers.map(t => t.getUniqueId()), ['existing-morning', 'existing-evening', '2']);
context.safeAppendLogRow_ = () => {};
context.fetchWorkflowRunsWithRetry_ = () => [
  {head_branch:'main', status:'in_progress', event:'workflow_dispatch', created_at:'2026-12-15T10:00:00Z'}
];
for (const [time, slot] of [['06:00','morning'],['11:30','noon'],['17:30','evening']]) {
  const when = '2026-12-16 ' + time;
  const project = vm.runInContext('PROJECTS.FRT', context);
  context.dispatchProjectForSlot_(project, when, Date.parse(when.replace(' ','T') + ':00+08:00'), when);
  assert.deepEqual(context.payload.inputs,{mode:'crawl',slot});
}
context.fetchWorkflowRunsWithRetry_ = () => [{
  id: 459, head_branch: 'main', status: 'completed', event: 'workflow_dispatch',
  created_at: '2026-12-30T04:03:41Z', display_title: 'FRT 01｜資料爬取與更新｜中午大型店家｜#459'
}];
const noon = '2026-12-30 11:30';
const duplicate = context.dispatchProjectForSlot_(vm.runInContext('PROJECTS.FRT', context), noon,
  Date.parse('2026-12-30T11:30:00+08:00'), '2026-12-30 12:04');
assert.equal(duplicate.outcome, 'SKIPPED_WINDOW_DUPLICATE');
assert.equal(duplicate.runId, '459');
console.log('Scheduler tests passed');
context.Utilities = {DigestAlgorithm:{SHA_256: 'sha256'}, computeDigest: (_,v) => v,
  base64Encode: v => v === 'expected' ? 'ifcA2spNKfeWgNI8anvkWk6XzfpldaV0Dh+/qY36weE=' : 'wrong'};
const other = clockTrigger('other', 'keep');
triggers.push(other);
context.PropertiesService.getScriptProperties = () => ({getProperty: () => 'wrong'});
assert.throws(() => context.repairSchedulerTriggers(), /試算表不符/);
assert.equal(triggers.length,4);
context.PropertiesService.getScriptProperties = () => ({getProperty: () => 'expected'});
context.repairSchedulerTriggers();
assert.equal(triggers.length,4);
assert.ok(triggers.includes(other));
assert.equal(context.repairNoonTrigger().installed,true);
assert.equal(nextId,5);

userProps.delete('NOON_TRIGGER_V2_Asia/Taipei_11:30');
const previous = triggers.find(t => t.getHandlerFunction() === 'runNoonSchedule');
assert.equal(context.runEveningSchedule(), '17:30 FRT');
assert.ok(!triggers.includes(previous));
assert.equal(nextId, 6);
assert.equal(context.runMorningSchedule(), '06:00 CTEE,FRT');
assert.equal(context.runNoonSchedule({triggerUid:'6'}), '11:30 FRT');
assert.equal(nextId, 6);
assert.equal(triggers.length, 4);
assert.ok(triggers.includes(other));

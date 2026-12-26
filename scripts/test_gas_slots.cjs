const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname, '../gas/Code.gs'), 'utf8');
const triggers = [];
const context = vm.createContext({
  ScriptApp: {
    getProjectTriggers: () => triggers,
    newTrigger(name) {
      return {
        timeBased() { return this; },
        everyDays(n) { assert.equal(n, 1); return this; },
        atHour(n) { assert.equal(n, 12); return this; },
        nearMinute(n) { assert.equal(n, 0); return this; },
        inTimezone(tz) { assert.equal(tz, 'Asia/Taipei'); return this; },
        create() {
          const t = {getHandlerFunction: () => name};
          triggers.push(t);
          return t;
        }
      };
    }
  },
  PropertiesService: {getScriptProperties: () => ({
    getProperty: key => key.startsWith('GITHUB_TOKEN_') ? 'fixture' : null,
    setProperty() {}
  })},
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
assert.equal(triggers.length, 1);
assert.equal(context.runNoonSchedule(), '12:00 FRT');
assert.equal(context.runEveningSchedule(), '17:30 FRT');
assert.equal(triggers.length, 1);
assert.equal(context.repairNoonTrigger().installed, true);
assert.equal(triggers.length, 1);
triggers.splice(0);
assert.equal(context.runEveningSchedule(), '17:30 FRT');
assert.equal(triggers.length, 1);
context.safeAppendLogRow_ = () => {};
context.fetchWorkflowRunsWithRetry_ = () => [
  {head_branch:'main', status:'in_progress', event:'workflow_dispatch', created_at:'2026-12-15T10:00:00Z'}
];
for (const [time, slot] of [['06:00','morning'],['12:00','noon'],['17:30','evening']]) {
  const when = '2026-12-16 ' + time;
  const project = vm.runInContext('PROJECTS.FRT', context);
  context.dispatchProjectForSlot_(project, when, Date.parse(when.replace(' ','T') + ':00+08:00'), when);
  assert.deepEqual(context.payload.inputs,{mode:'crawl',slot});
}
console.log('Scheduler tests passed');

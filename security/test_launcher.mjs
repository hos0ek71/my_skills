import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';

const html = readFileSync('job-serch/mcp_server/launcher.html', 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(resolve => setImmediate(resolve));
const host = 'https://host.example.test';

function launch() {
  const sent = [];
  let listener, click;
  const button = {disabled: true, addEventListener: (_, fn) => { click = fn; }};
  const parent = {postMessage(message, target) { sent.push({message, target}); }};
  const window = {addEventListener: (_, fn) => { listener = fn; }};
  const document = {getElementById: id => id === 'start' ? button : {}};
  runInNewContext(script, {parent, window, document, setTimeout: () => 0, clearTimeout() {}});
  const receive = (data, origin = host, source = parent) => listener({data:{jsonrpc:'2.0', ...data}, origin, source});
  return {button, sent, receive, click: isTrusted => click({isTrusted})};
}

test('launcher waits for valid host initialization', async () => {
  const app = launch();
  app.receive({id:1, result:{}});
  await tick();
  assert.equal(app.button.disabled, true);
});

test('launcher requires one genuine click and keeps the negotiated host channel', async () => {
  const app = launch();
  const ack = {id:1, result:{protocolVersion:'2026-01-26',hostInfo:{name:'Fixture',version:'1'},
                            hostCapabilities:{message:{}},hostContext:{}}};
  app.receive(ack, host, {});
  await tick();
  assert.equal(app.button.disabled, true);
  app.receive(ack);
  await tick();
  assert.equal(app.button.disabled, false);
  app.receive({method:'ui/resource-teardown',id:5}, 'https://other.example.test');
  assert.equal(app.button.disabled, false);
  await app.click(false);
  assert.equal(app.sent.filter(x => x.message.method === 'ui/message').length, 0);
  void app.click(true);
  void app.click(true);
  const messages = app.sent.filter(x => x.message.method === 'ui/message');
  assert.equal(messages.length, 1);
  assert.equal(messages[0].target, host);
  assert.match(messages[0].message.params.content[0].text, /get_notion_sources\(\{\}\)/);
});

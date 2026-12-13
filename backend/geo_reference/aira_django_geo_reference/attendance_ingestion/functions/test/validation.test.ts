import test from 'node:test';
import assert from 'node:assert/strict';
import { AppError } from '../src/core/errors';
import {
  inputHash, normalizeEmail, normalizeEmployeeId, normalizeFullName, validateCreateInput,
  validateSetActiveInput, validateUpdateInput,
} from '../src/core/validation';

const base = { employeeId: ' emp-001 ', fullName: '  Asha Verma ', email: ' Asha@Demo.TEST ', password: ' pass word1 ', isActive: true, requestId: 'req-1234567890abcdef' };
const fields = (fn: () => unknown) => { try { fn(); } catch (e) { return (e as AppError).fields ?? { reason: (e as AppError).reason }; } return null; };

test('employee ID is trimmed and upper-cased; unsafe IDs are rejected', () => {
  assert.equal(normalizeEmployeeId(' emp-001 '), 'EMP-001');
  for (const bad of ['', 'a', '-abc', 'a/b', 'a.b', 'a b', 'x'.repeat(33), 'É-001', 5, null]) assert.equal(normalizeEmployeeId(bad), null, String(bad));
  assert.equal(normalizeEmployeeId('x'.repeat(32)), 'X'.repeat(32));
});
test('full name supports Unicode, trims, and rejects control characters / bad length', () => {
  assert.equal(normalizeFullName('  अनन्या देशमुख '), 'अनन्या देशमुख');
  assert.equal(normalizeFullName('Zoë Müller'), 'Zoë Müller');
  for (const bad of ['', ' a ', 'a\u0000b', 'ab\ncd', 'x'.repeat(101), 3]) assert.equal(normalizeFullName(bad), null, JSON.stringify(bad));
});
test('email is trimmed and lower-cased', () => {
  assert.equal(normalizeEmail(' Asha@Demo.TEST '), 'asha@demo.test');
  for (const bad of ['', 'a', 'a@b', 'a b@c.d', '@c.d', 'x'.repeat(65) + '@c.de']) assert.equal(normalizeEmail(bad), null, bad);
});
test('valid create input is normalized; the password is untouched', () => {
  const v = validateCreateInput(base);
  assert.deepEqual([v.employeeId, v.fullName, v.email, v.password], ['EMP-001', 'Asha Verma', 'asha@demo.test', ' pass word1 ']);
});
test('each invalid field is reported', () => {
  assert.ok(fields(() => validateCreateInput({ ...base, employeeId: '' }))?.employeeId);
  assert.ok(fields(() => validateCreateInput({ ...base, fullName: 'a' }))?.fullName);
  assert.ok(fields(() => validateCreateInput({ ...base, email: 'nope' }))?.email);
  assert.ok(fields(() => validateCreateInput({ ...base, password: 'short' }))?.password);
  assert.ok(fields(() => validateCreateInput({ ...base, isActive: 'yes' }))?.isActive);
  assert.ok(fields(() => validateCreateInput({ ...base, requestId: 'x' }))?.requestId);
  assert.ok(fields(() => validateCreateInput(null)));
  assert.ok(fields(() => validateCreateInput([base])));
});
test('privilege-related and unknown fields are rejected', () => {
  for (const extra of [{ role: 'admin' }, { isAdmin: true }, { uid: 'x' }, { claims: {} }]) {
    const e = (() => { try { validateCreateInput({ ...base, ...extra }); return undefined; } catch (x) { return x as AppError; } })();
    assert.equal(e?.reason, 'unexpected_field');
  }
});
test('update / status inputs only accept their own keys', () => {
  assert.deepEqual(validateUpdateInput({ uid: 'u1', fullName: ' New Name ' }), { uid: 'u1', fullName: 'New Name' });
  for (const extra of [{ employeeId: 'X1' }, { email: 'a@b.cd' }, { role: 'admin' }]) {
    assert.equal(fields(() => validateUpdateInput({ uid: 'u1', fullName: 'Okay Name', ...extra }))?.[Object.keys(extra)[0]], 'Not allowed.');
  }
  assert.ok(fields(() => validateUpdateInput({ uid: 'a/b', fullName: 'Okay Name' }))?.uid);
  assert.deepEqual(validateSetActiveInput({ uid: 'u1', isActive: false }), { uid: 'u1', isActive: false });
  assert.ok(fields(() => validateSetActiveInput({ uid: 'u1', isActive: 'no' }))?.isActive);
  assert.ok(fields(() => validateSetActiveInput({ uid: 'u1', isActive: true, role: 'admin' })));
});
test('the request hash ignores the password and differs when details change', () => {
  const a = validateCreateInput(base);
  assert.equal(inputHash(a), inputHash(validateCreateInput({ ...base, password: 'another-password' })));
  assert.notEqual(inputHash(a), inputHash(validateCreateInput({ ...base, fullName: 'Someone Else' })));
});

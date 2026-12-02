import { describe, expect, it, beforeEach } from 'vitest';
import { clearPapelariaSpAction, peekPapelariaSpAction, queuePapelariaSpAction, takePapelariaSpAction } from './papelariaPendingSpAction';

describe('papelariaPendingSpAction', () => {
  beforeEach(() => clearPapelariaSpAction());
  it('enfileira e consome para a SP correta', () => {
    queuePapelariaSpAction('imposicao', { ano: 2026, nr_os: 6001 });
    expect(peekPapelariaSpAction()?.action).toBe('imposicao');
    expect(takePapelariaSpAction(2026, 6000)).toBeNull();
    expect(takePapelariaSpAction(2026, 6001)).toBe('imposicao');
    expect(takePapelariaSpAction(2026, 6001)).toBeNull();
  });
});

// Ripagem Maker: ganchos entre os módulos da tela.
// Em vez de reatribuir funções globais como loadSwapPlan, cada módulo se inscreve num evento.
// A ordem de execução é a ordem de inscrição, e a falha de um módulo não impede os outros.
(() => {
 const RM = window.RM = window.RM || {};
 const hooks = new Map();
 const report = (name, error) => console.error(`[Ripagem Maker] Falha no gancho "${name}":`, error);

 // Inscreve fn no evento. Devolve uma função que cancela a inscrição.
 RM.on = (name, fn) => {
  if (!hooks.has(name)) hooks.set(name, []);
  hooks.get(name).push(fn);
  return () => { const list = hooks.get(name) || []; const i = list.indexOf(fn); if (i >= 0) list.splice(i, 1); };
 };

 // Avisa todos os inscritos, um de cada vez. Quem devolve uma promessa é aguardado antes do próximo.
 RM.emit = async (name, ...args) => {
  for (const fn of [...(hooks.get(name) || [])]) {
   try { await fn(...args); } catch (error) { report(name, error); }
  }
 };

 // Passa um valor por todos os inscritos. Cada um pode devolver um valor novo (undefined mantém o atual)
 // ou null para cancelar a ação; nesse caso pipe devolve null e quem chamou não continua.
 RM.pipe = async (name, value) => {
  for (const fn of [...(hooks.get(name) || [])]) {
   let next;
   try { next = await fn(value); } catch (error) { report(name, error); continue; }
   if (next === null) return null;
   if (next !== undefined) value = next;
  }
  return value;
 };
})();

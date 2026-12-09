// Lets any "Ask in chat" button on the page send a prompt to the live assistant.
export const ASK_EVENT = 'nexa:ask';

export function askAssistant(prompt: string) {
  document.getElementById('assistant')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  window.dispatchEvent(new CustomEvent<string>(ASK_EVENT, { detail: prompt }));
}

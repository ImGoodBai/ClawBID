// Untrusted model, file and project text must never become executable markup.
function escapeHTML(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function safeHTML(value) {
    return DOMPurify.sanitize(String(value ?? ''), {FORBID_TAGS: ['script','iframe','object','embed','form','input','button','textarea','style'], FORBID_ATTR: ['style'], ALLOW_DATA_ATTR: true});
}

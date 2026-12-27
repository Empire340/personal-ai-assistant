
document.querySelectorAll('[data-open-auth]').forEach(b=>b.onclick=()=>{document.getElementById('auth-modal').classList.remove('hidden')});
document.querySelector('.modal-close').onclick=()=>document.getElementById('auth-modal').classList.add('hidden');
document.getElementById('auth-form').onsubmit=e=>{e.preventDefault();location.href='https://empire340-personal-ai-assistant.streamlit.app/'};
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{document.getElementById('landing-view').classList.add('hidden');document.getElementById('app-view').classList.remove('hidden')});

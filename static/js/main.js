// Natures Cure - Main JS - Moved from base.html, no change
function openCart(){document.getElementById('cartDrawer').classList.add('open');document.getElementById('overlay').classList.add('show')}
function closeCart(){document.getElementById('cartDrawer').classList.remove('open');document.getElementById('overlay').classList.remove('show')}
function openModal(id){document.getElementById(id).classList.add('show')}
function closeModal(id){document.getElementById(id).classList.remove('show')}
function showToast(msg){const t=document.getElementById('toast');t.textContent=msg||'Added to cart!';t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2500)}
function playGreeting(){alert('Voice greeting playing...')}
function claimTip(){showToast('Tip claimed! Come back tomorrow 🔥')}
function shareTip(){showToast('Tip link copied! Share am')}
function setLang(l){document.getElementById('btnEN').classList.toggle('active',l==='en');document.getElementById('btnHA').classList.toggle('active',l==='ha');showToast(l==='ha' ? 'Hausa mode coming soon' : 'English mode')}
function closeVoiceBar(){document.getElementById('voiceBar').style.display='none'}
function spawnPill(){const c=document.getElementById('leaves');if(!c)return;const el=document.createElement('div');el.className='fall-item';el.style.left=Math.random()*95+'vw';el.style.animationDuration=(4+Math.random()*4)+'s';const types=['<div class="real-capsule"><div class="cap-green"></div><div class="cap-white"></div></div>','<div class="real-capsule"><div class="cap-orange"></div><div class="cap-white"></div></div>','<div class="real-capsule"><div class="cap-red"></div><div class="cap-yellow"></div></div>','<div class="softgel"></div>','<div class="leaf-real"></div>'];el.innerHTML=types[Math.floor(Math.random()*types.length)];el.onclick=()=>el.remove();c.appendChild(el);setTimeout(()=>el.remove(),9000)}
setInterval(spawnPill,900);
for(let i=0;i<5;i++) setTimeout(spawnPill,i*400);
setTimeout(()=>{const p=document.getElementById('livePopup');if(p)p.classList.add('show');setTimeout(()=>p.classList.remove('show'),5000)},4000);

// --- REAL Transparent Login Modal ---
function showLoginModal(){
  const m = document.getElementById('loginModalTransparent');
  if(m) m.classList.add('show');
}
function closeLoginModal(){
  const m = document.getElementById('loginModalTransparent');
  if(m) m.classList.remove('show');
}

// Auto-wire ALL buttons wey need login
document.addEventListener('DOMContentLoaded', function(){
  // Any button/link with class "need-login" or "add-to-cart-btn"
  document.querySelectorAll('.need-login, .add-to-cart-btn, .buy-now-btn, .checkout-btn').forEach(btn => {
    btn.addEventListener('click', function(e){
      if(!window.isLoggedIn){
        e.preventDefault();
        e.stopPropagation();
        showLoginModal();
        return false;
      }
      // If logged in, make e continue normal
    });
  });
});
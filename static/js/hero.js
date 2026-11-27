// hero.js - auto carousel + dots + swipe
const track = document.getElementById('heroTrack');
const dotsWrap = document.getElementById('heroDots');
if (track) {
  const slides = track.children;
  let index = 0, timer;

  // Create dots
  for (let i = 0; i < slides.length; i++) {
    const d = document.createElement('button');
    d.onclick = () => { goTo(i); reset(); };
    dotsWrap.appendChild(d);
  }
  const dots = dotsWrap.children;

  function goTo(i) {
    index = (i + slides.length) % slides.length;
    track.style.transform = `translateX(-${index * 100}%)`;
    [...dots].forEach((d, k) => d.classList.toggle('active', k === index));
  }
  function reset() { clearInterval(timer); timer = setInterval(() => goTo(index + 1), 5000); }

  document.getElementById('prevBtn').onclick = () => { goTo(index - 1); reset(); };
  document.getElementById('nextBtn').onclick = () => { goTo(index + 1); reset(); };

  // Swipe for phone
  let startX = 0;
  track.addEventListener('touchstart', e => startX = e.touches[0].clientX);
  track.addEventListener('touchend', e => {
    let dx = e.changedTouches[0].clientX - startX;
    if (dx < -50) goTo(index + 1);
    if (dx > 50) goTo(index - 1);
    reset();
  });

  goTo(0); reset();
}
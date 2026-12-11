const launch = document.querySelector('.launch');
const drone = document.querySelector('#launch-drone');
const enter = document.querySelector('.enter');
const motion = matchMedia('(prefers-reduced-motion: reduce)');
let frame;
let leaving = false;
window.history.scrollRestoration = 'manual';

function goToConsole() {
  if (leaving) return;
  leaving = true;
  launch.classList.add('is-leaving');
  window.setTimeout(() => window.location.assign(enter.href), 270);
}

function draw() {
  frame = undefined;
  if (motion.matches || leaving) return;
  const travel = Math.max(1, launch.offsetHeight - launch.firstElementChild.offsetHeight);
  const progress = Math.max(0, Math.min(1, window.scrollY / travel));
  const fade = Math.max(0, (progress - .86) / .14);
  const orbit = -34 + progress * 355;
  const inclination = 71 - 32 * Math.sin(progress * Math.PI);
  const radius = 104 + (innerWidth <= 730 ? 16 : 0);
  drone.cameraOrbit = orbit + 'deg ' + inclination + 'deg ' + radius + '%';
  launch.style.setProperty('--phase', progress);
  launch.style.setProperty('--exit', fade.toFixed(3));
  launch.style.setProperty('--title-shift', (-34 * progress) + 'px');
  if (progress >= .995) goToConsole();
}

function schedule() {
  if (!frame) frame = window.requestAnimationFrame(draw);
}

enter.addEventListener('click', event => {
  if (motion.matches || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  goToConsole();
});
window.addEventListener('scroll', schedule, { passive: true });
window.addEventListener('resize', schedule);
window.addEventListener('pageshow', event => {
  if (event.persisted || leaving) {
    leaving = false;
    launch.classList.remove('is-leaving');
    window.scrollTo(0, 0);
  }
  schedule();
});
schedule();

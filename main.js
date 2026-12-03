/* ==========================================================================
   SOKERI — interaction layer
   No dependencies. No analytics. No network calls.
   ========================================================================== */

(function () {
  'use strict';

  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  var canHover = window.matchMedia('(hover: hover) and (pointer: fine)');

  /* ---------------------------------------------------------------- header */

  var head = document.getElementById('site-head');
  var progress = document.querySelector('.progress span');
  var scrollQueued = false;

  function onScroll() {
    var y = window.pageYOffset || document.documentElement.scrollTop;
    if (progress) {
      var max = document.documentElement.scrollHeight - window.innerHeight;
      var ratio = max > 0 ? Math.min(1, Math.max(0, y / max)) : 0;
      progress.style.transform = 'scaleX(' + ratio.toFixed(4) + ')';
    }
    if (head) head.classList.toggle('is-stuck', y > 14);
    scrollQueued = false;
  }

  window.addEventListener('scroll', function () {
    if (!scrollQueued) {
      scrollQueued = true;
      window.requestAnimationFrame(onScroll);
    }
  }, { passive: true });
  onScroll();

  /* ------------------------------------------------------------ mobile nav */

  var toggle = document.getElementById('nav-toggle');
  var nav = document.getElementById('nav');

  function setNav(open) {
    if (!nav || !toggle) return;
    nav.classList.toggle('is-open', open);
    document.body.classList.toggle('nav-open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  }

  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      setNav(!nav.classList.contains('is-open'));
    });
    nav.addEventListener('click', function (event) {
      if (event.target.closest('a')) setNav(false);
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) {
        setNav(false);
        toggle.focus();
      }
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 860 && nav.classList.contains('is-open')) setNav(false);
    });
  }

  /* ------------------------------------------------------------- marquee */

  var tickerToggle = document.getElementById('ticker-toggle');
  var tickerTrack = document.getElementById('ticker-track');

  if (tickerToggle && tickerTrack) {
    tickerToggle.addEventListener('click', function () {
      var paused = !tickerTrack.classList.contains('is-paused');
      tickerTrack.classList.toggle('is-paused', paused);
      tickerToggle.setAttribute('aria-pressed', paused ? 'true' : 'false');
      tickerToggle.setAttribute('aria-label', paused ? 'Resume the scrolling names' : 'Pause the scrolling names');
    });
  }

  /* --------------------------------------------------------------- reveals */

  var revealables = document.querySelectorAll('.reveal');
  var bandFigure = document.getElementById('band-figure');

  if ('IntersectionObserver' in window) {
    var revealObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          revealObserver.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -6% 0px', threshold: 0.06 });

    revealables.forEach(function (el) {
      if (reduceMotion.matches) el.classList.add('is-in');
      else revealObserver.observe(el);
    });

    if (bandFigure) {
      var bandObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            bandFigure.classList.add('is-in');
            bandObserver.disconnect();
          }
        });
      }, { threshold: 0.25 });
      bandObserver.observe(bandFigure);
    }
  } else {
    revealables.forEach(function (el) { el.classList.add('is-in'); });
    if (bandFigure) bandFigure.classList.add('is-in');
  }

  /* ------------------------------------------------------------ 3D tilt */

  if (canHover.matches && !reduceMotion.matches) {
    document.querySelectorAll('.card').forEach(function (card) {
      var frame = 0;
      var last = null;

      card.addEventListener('pointermove', function (event) {
        last = event;
        if (frame) return;
        frame = window.requestAnimationFrame(function () {
          frame = 0;
          if (!last) return;
          var rect = card.getBoundingClientRect();
          if (!rect.width || !rect.height) return;
          var px = (last.clientX - rect.left) / rect.width;
          var py = (last.clientY - rect.top) / rect.height;
          card.style.setProperty('--ry', ((px - 0.5) * 7).toFixed(2) + 'deg');
          card.style.setProperty('--rx', ((0.5 - py) * 5.5).toFixed(2) + 'deg');
          card.style.setProperty('--mx', (px * 100).toFixed(1) + '%');
          card.style.setProperty('--my', (py * 100).toFixed(1) + '%');
          card.classList.add('is-tilting');
        });
      });

      card.addEventListener('pointerleave', function () {
        if (frame) { window.cancelAnimationFrame(frame); frame = 0; }
        last = null;
        card.classList.remove('is-tilting');
        card.style.setProperty('--ry', '0deg');
        card.style.setProperty('--rx', '0deg');
      });
    });
  }

  /* ------------------------------------------------------------ hero field
     A small WebGL point field: a bloodstream of amber and mint motes
     streaming toward the viewer, with pointer parallax. If WebGL is
     unavailable the CSS gradients behind it remain.
     ------------------------------------------------------------------- */

  var canvas = document.getElementById('hero-canvas');
  if (!canvas) return;

  var gl = null;
  try {
    gl = canvas.getContext('webgl', {
      alpha: true,
      antialias: false,
      depth: false,
      stencil: false,
      premultipliedAlpha: true
    }) || canvas.getContext('experimental-webgl');
  } catch (error) {
    gl = null;
  }

  if (!gl) {
    canvas.style.display = 'none';
    return;
  }

  var VERT = [
    'attribute vec3 a_pos;',
    'attribute float a_rand;',
    'uniform float u_time;',
    'uniform float u_pixel;',
    'uniform float u_spread;',
    'uniform vec2 u_mouse;',
    'varying vec3 v_color;',
    'varying float v_alpha;',
    'void main () {',
    '  float z = fract(a_pos.z + u_time * 0.032);',
    '  float persp = 0.30 + z * 0.98;',
    '  float wob = sin(a_pos.z * 41.0 + u_time * 0.5 + a_rand * 6.283) * 0.028;',
    '  float x = a_pos.x * u_spread * persp + wob;',
    '  float y = a_pos.y * persp + cos(a_pos.z * 33.0 + u_time * 0.42 + a_rand * 6.283) * 0.026;',
    '  x += u_mouse.x * 0.045 * persp;',
    '  y += u_mouse.y * 0.045 * persp;',
    '  gl_Position = vec4(x, y, 0.0, 1.0);',
    '  float fade = smoothstep(0.0, 0.12, z) * (1.0 - smoothstep(0.88, 1.0, z));',
    '  v_alpha = fade * (0.16 + 0.44 * a_rand) * (0.50 + persp * 0.40);',
    '  float t = clamp(a_pos.y * 1.15 + 0.5, 0.0, 1.0);',
    '  v_color = mix(vec3(0.16, 0.86, 0.70), vec3(1.0, 0.62, 0.24), t);',
    '  gl_PointSize = u_pixel * (0.9 + a_rand * 1.9) * persp;',
    '}'
  ].join('\n');

  var FRAG = [
    'precision mediump float;',
    'varying vec3 v_color;',
    'varying float v_alpha;',
    'void main () {',
    '  vec2 d = gl_PointCoord - vec2(0.5);',
    '  float r = length(d);',
    '  float a = smoothstep(0.5, 0.02, r);',
    '  a *= a;',
    '  gl_FragColor = vec4(v_color * a * v_alpha, a * v_alpha);',
    '}'
  ].join('\n');

  function compile(type, source) {
    var shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  }

  var vs = compile(gl.VERTEX_SHADER, VERT);
  var fs = compile(gl.FRAGMENT_SHADER, FRAG);
  if (!vs || !fs) {
    canvas.style.display = 'none';
    return;
  }

  var program = gl.createProgram();
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    canvas.style.display = 'none';
    return;
  }
  gl.useProgram(program);

  var small = window.innerWidth < 760;
  var count = small ? 1600 : 4200;
  var positions = new Float32Array(count * 3);
  var randoms = new Float32Array(count);
  var TAU = Math.PI * 2;

  for (var i = 0; i < count; i++) {
    var angle = Math.random() * TAU;
    var radius = 0.18 + Math.pow(Math.random(), 0.62) * 0.95;
    positions[i * 3] = Math.cos(angle) * radius;
    positions[i * 3 + 1] = Math.sin(angle) * radius * 0.62;
    positions[i * 3 + 2] = Math.random();
    randoms[i] = Math.random();
  }

  var posBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, posBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, positions, gl.STATIC_DRAW);

  var randBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, randBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, randoms, gl.STATIC_DRAW);

  var aPos = gl.getAttribLocation(program, 'a_pos');
  var aRand = gl.getAttribLocation(program, 'a_rand');
  gl.enableVertexAttribArray(aPos);
  gl.bindBuffer(gl.ARRAY_BUFFER, posBuffer);
  gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(aRand);
  gl.bindBuffer(gl.ARRAY_BUFFER, randBuffer);
  gl.vertexAttribPointer(aRand, 1, gl.FLOAT, false, 0, 0);

  var uTime = gl.getUniformLocation(program, 'u_time');
  var uPixel = gl.getUniformLocation(program, 'u_pixel');
  var uSpread = gl.getUniformLocation(program, 'u_spread');
  var uMouse = gl.getUniformLocation(program, 'u_mouse');

  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.clearColor(0, 0, 0, 0);

  var pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  var dpr = 1;
  var running = true;
  var visible = true;
  var start = performance.now();

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    var width = canvas.clientWidth || window.innerWidth;
    var height = canvas.clientHeight || window.innerHeight;
    canvas.width = Math.max(1, Math.round(width * dpr));
    canvas.height = Math.max(1, Math.round(height * dpr));
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform1f(uPixel, dpr * 2.1);
    var aspect = width / Math.max(height, 1);
    gl.uniform1f(uSpread, Math.max(0.58, Math.min(1.45, aspect / 1.55)));
    draw(0.001);
  }

  function draw(now) {
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform1f(uTime, now);
    gl.uniform2f(uMouse, pointer.x, pointer.y);
    gl.drawArrays(gl.POINTS, 0, count);
  }

  function frame(now) {
    if (!running) return;
    pointer.x += (pointer.tx - pointer.x) * 0.045;
    pointer.y += (pointer.ty - pointer.y) * 0.045;
    draw((now - start) / 1000);
    window.requestAnimationFrame(frame);
  }

  window.addEventListener('pointermove', function (event) {
    pointer.tx = (event.clientX / window.innerWidth - 0.5) * 2;
    pointer.ty = (event.clientY / window.innerHeight - 0.5) * -2;
  }, { passive: true });

  var resizeTimer = 0;
  window.addEventListener('resize', function () {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(function () {
      resize();
      if (reduceMotion.matches || !running) draw(performance.now() / 1000);
    }, 140);
  });

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      running = false;
    } else if (!reduceMotion.matches && visible) {
      running = true;
      start = performance.now();
      window.requestAnimationFrame(frame);
    }
  });

  if ('IntersectionObserver' in window) {
    var heroObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        visible = entry.isIntersecting;
        if (!visible) {
          running = false;
        } else if (!document.hidden && !reduceMotion.matches && !running) {
          running = true;
          start = performance.now();
          window.requestAnimationFrame(frame);
        }
      });
    }, { threshold: 0.02 });
    heroObserver.observe(canvas);
  }

  resize();

  if (reduceMotion.matches) {
    draw(0);
  } else {
    window.requestAnimationFrame(frame);
  }

  var motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  var onMotionChange = function (event) {
    if (event.matches) {
      running = false;
      draw(1.2);
    } else if (visible && !document.hidden) {
      running = true;
      start = performance.now();
      window.requestAnimationFrame(frame);
    }
  };
  if (motionQuery.addEventListener) motionQuery.addEventListener('change', onMotionChange);
  else if (motionQuery.addListener) motionQuery.addListener(onMotionChange);
})();

/* ==========================================================================
   Picker — three questions, one game. Progressive: the section stays hidden
   when this file does not run.
   ========================================================================== */

(function () {
  'use strict';

  var section = document.getElementById('picker');
  var form = document.getElementById('picker-form');
  var out = document.getElementById('picker-result');
  if (!section || !form || !out) return;

  var GAMES = {
    hypodash: {
      name: 'HypoDash',
      url: 'https://erdalbirinci.github.io/HypoDash/',
      why: 'Sixty seconds, both ends of the band, no reading required. The closest thing here to an arcade cabinet.'
    },
    pancreas: {
      name: 'Pancreas Inc.',
      url: 'https://erdalbirinci.github.io/PancreasINC/play.html',
      why: 'Quick shifts, no timer, and a whole factory to keep alive. Reactions help, but the day is won by planning.'
    },
    sokerdeck: {
      name: 'SokerDeck',
      url: 'https://erdalbirinci.github.io/SokerDeck/',
      why: 'A deckbuilder with no clock. You can sit with a hand for as long as you like and still lose to a bad draw.'
    },
    carbguessr: {
      name: 'CarbGuessr',
      url: 'https://erdalbirinci.github.io/CarbGuessr/',
      why: 'Twenty plates, two numbers each, and a reveal that explains the trap. Ten minutes is a full run.'
    },
    '3am': {
      name: '3 A.M. Compression Low',
      url: 'https://3-a-m-compression-low-3b7czk.freebuff.site/',
      why: 'A pass-and-play card game for two to five people on one phone. It is about the room, not the score.'
    },
    sokeripet: {
      name: 'SokeriPet',
      url: 'https://erdalbirinci.github.io/SokeriPet/',
      why: 'A Chrome side-panel pet that reads one number while you work. Nothing to win, nothing to time.'
    }
  };

  function read(name) {
    var checked = form.querySelector('input[name="' + name + '"]:checked');
    return checked ? checked.value : '';
  }

  function choose(time, company, mood) {
    if (company === 'together') return '3am';
    if (mood === 'background') return 'sokeripet';
    if (mood === 'react') return time === 'minute' ? 'hypodash' : 'pancreas';
    return time === 'evening' ? 'sokerdeck' : 'carbguessr';
  }

  function render() {
    var key = choose(read('time'), read('company'), read('mood'));
    var game = GAMES[key];
    if (!game) return;

    out.textContent = '';

    var label = document.createElement('p');
    label.className = 'picker-label';
    label.textContent = 'Your game';

    var title = document.createElement('h3');
    title.textContent = game.name;

    var why = document.createElement('p');
    why.textContent = game.why;

    var link = document.createElement('a');
    link.className = 'btn btn-primary';
    link.href = game.url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = 'Play ' + game.name;

    out.appendChild(label);
    out.appendChild(title);
    out.appendChild(why);
    out.appendChild(link);
  }

  section.hidden = false;
  form.addEventListener('change', render);
  render();
})();

/* ==========================================================================
   Legal pages — the table of contents is open on desktop, folded on phones.
   ========================================================================== */

(function () {
  'use strict';

  var tocs = document.querySelectorAll('details.toc');
  if (!tocs.length) return;

  var wide = window.matchMedia('(min-width: 901px)');

  function apply() {
    for (var i = 0; i < tocs.length; i++) {
      if (wide.matches) tocs[i].setAttribute('open', '');
      else tocs[i].removeAttribute('open');
    }
  }

  apply();
  if (wide.addEventListener) wide.addEventListener('change', apply);
  else if (wide.addListener) wide.addListener(apply);
})();

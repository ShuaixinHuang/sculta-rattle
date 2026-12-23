'use strict';

// Tracks contain camera poses only. They never reference a mesh or its GPU buffers.
function createDirector({canvas, draw, camera, setCamera, name, save, status}) {
  const el = id => document.getElementById(id);
  const fps = 30, fields = ['yaw', 'pitch', 'zoom', 'panX', 'panY'];
  const sizes = {wide: [1280, 720], tall: [720, 1280], square: [960, 960]};
  const curves = ['linear', 'smooth', 'cut'];
  const history = [], future = [];
  const markers = new Map();
  let holds = [];
  let take, frame = 0, animation = 0, recording, generation = 0;
  const guide = text => el('guide').textContent = text;
  const limit = (x, low, high) => Math.min(high, Math.max(low, x));
  const time = f => [Math.floor(f / (fps * 60)), Math.floor(f / fps) % 60, f % fps]
    .map(n => String(n).padStart(2, '0')).join(':');

  function template(type, length) {
    const start = camera();
    const keys = [{...start, frame: 0}];
    if (type === 'orbit') {
      // Quarter turns disambiguate a full revolution from identical endpoints.
      for (let i = 1; i <= 4; i++) {
        keys.push({...start, frame: Math.round(i * length / 4), yaw: start.yaw + i * Math.PI / 2});
      }
    } else if (type === 'detail') {
      // Keep the chosen point in the center, including after a manual pan.
      const zoom = Math.min(100, start.zoom * 1.85);
      const ratio = zoom / start.zoom;
      const close = {...start, zoom, panX: start.panX * ratio, panY: start.panY * ratio};
      const enter = Math.round((length - Math.min(fps, length / 3)) / 2);
      keys.push({...close, frame: enter}, {...close, frame: length - enter}, {...start, frame: length});
    } else {
      const end = {...start, frame: length};
      if (type === 'rise') end.pitch = start.pitch + Math.PI / 3;
      else end.zoom = limit(start.zoom * (type === 'push' ? 1.8 : 1 / 1.8), .1, 100);
      keys.push(end);
    }
    return {version: 1, fps, length, aspect: el('aspect').value, curve: type === 'orbit' ? 'linear' : 'smooth', keys};
  }

  function poseAt(f) {
    const {keys, curve} = take;
    const i = keys.findIndex(key => key.frame >= f);
    if (i < 0) return keys[keys.length - 1];
    const b = keys[i];
    if (!i || f === b.frame) return b;
    const a = keys[i - 1];
    if (curve === 'cut') return a;
    let t = (f - a.frame) / (b.frame - a.frame);
    if (curve === 'smooth') t = t * t * (3 - 2 * t);
    const result = {};
    for (const field of fields) {
      let delta = b[field] - a[field];
      if (field === 'yaw' || field === 'pitch') delta = Math.atan2(Math.sin(delta), Math.cos(delta));
      result[field] = a[field] + delta * t;
    }
    return result;
  }

  function seek(f) {
    markers.get(frame)?.classList.remove('current');
    frame = limit(Math.round(f), 0, take.length);
    setCamera(poseAt(frame));
    el('scrub').value = frame;
    el('clock').textContent = time(frame);
    const held = holds.some(([a, b]) => frame >= a && frame < b);
    el('clock').classList.toggle('held', held);
    el('scrub').setAttribute('aria-valuetext', time(frame) + (held ? ' 定格' : ''));
    const current = markers.get(frame);
    current?.classList.add('current');
    el('key').textContent = current ? '更新关键帧' : '＋ 关键帧';
    el('remove').disabled = !current || take.keys.length === 1;
  }

  function refresh(f) {
    el('aspect').value = take.aspect;
    const [w, h] = sizes[take.aspect];
    canvas.style.setProperty('--aspect', w / h);
    el('seconds').value = take.length / fps;
    el('scrub').max = take.length;
    el('curve').value = take.curve;
    el('undo').disabled = !history.length;
    el('redo').disabled = !future.length;
    // Derive holds from consecutive equal poses. Even older v1 readers play them.
    holds = [];
    take.keys.forEach((key, i) => {
      const prev = take.keys[i - 1];
      if (prev && fields.every(field => prev[field] === key[field])) {
        holds.push([prev.frame, key.frame]);
      }
    });
    el('holds').replaceChildren(...holds.map(([a, b]) => {
      const band = document.createElement('span');
      band.style.left = (100 * a / take.length) + '%';
      band.style.width = (100 * (b - a) / take.length) + '%';
      return band;
    }));
    const stillFrames = holds.reduce((sum, [a, b]) => sum + b - a, 0);
    el('count').textContent = (stillFrames ? '定格 ' + +(stillFrames / fps).toFixed(2) + ' 秒 · ' : '') +
      take.keys.length + ' 个关键帧 · ' + fps + ' FPS';
    markers.clear();
    el('keys').replaceChildren(...take.keys.map(key => {
      const button = document.createElement('button');
      markers.set(key.frame, button);
      button.dataset.frame = key.frame;
      button.textContent = '◆';
      button.style.left = (100 * key.frame / take.length) + '%';
      button.title = '跳到关键帧 ' + time(key.frame);
      button.setAttribute('aria-label', button.title);
      button.onclick = () => { pause(); seek(key.frame); };
      return button;
    }));
    el('ticks').replaceChildren(...Array.from({length: 5}, (_, i) => {
      const tick = document.createElement('span');
      tick.textContent = take.length * i / (4 * fps) + 's';
      return tick;
    }));
    seek(f);
  }

  function edit(next, f = frame) {
    pause();
    generation++;
    future.length = 0;
    history.push({take, frame});
    if (history.length > 30) history.shift();
    take = next;
    refresh(f);
    guide('拖动画面调整构图，再添加或更新关键帧。');
  }

  function restore(from, to, message) {
    if (!from.length) return;
    pause();
    generation++;
    to.push({take, frame});
    const state = from.pop();
    take = state.take;
    refresh(state.frame);
    guide(message);
  }

  function insertHold() {
    pause();
    const duration = Number(el('holdSeconds').value) * fps;
    const length = take.length + duration;
    if (length > 60 * fps) return guide('定格后会超过 60 秒，请缩短镜头或选择更短的定格。');
    const pose = camera();
    const keys = take.keys.filter(key => key.frame < frame);
    keys.push({...pose, frame}, {...pose, frame: frame + duration});
    for (const key of take.keys) {
      if (key.frame > frame) keys.push({...key, frame: key.frame + duration});
    }
    edit({...take, length, keys});
    guide('已定格 ' + duration / fps + ' 秒，后续镜头已顺延。点击「从头」预览。');
  }

  function pause() {
    cancelAnimationFrame(animation);
    animation = 0;
    el('play').textContent = '▶ 播放';
    if (recording) stopRecording(false);
  }

  function play() {
    if (animation) return pause();
    if (frame === take.length) seek(0);
    const start = performance.now() - frame * 1000 / fps;
    el('play').textContent = 'Ⅱ 暂停';
    function tick(now) {
      const elapsed = Math.max(0, Math.floor((now - start) * fps / 1000));
      if (elapsed >= take.length && (recording || !el('loop').checked)) {
        seek(take.length);
        // seek() schedules a WebGL draw. Do not stop before that draw reaches capture().
        if (recording) recording.finishing = true;
        else pause();
        return;
      }
      const f = elapsed % take.length;
      if (f !== frame) seek(f);
      animation = requestAnimationFrame(tick);
    }
    animation = requestAnimationFrame(tick);
  }

  function show(open) {
    pause();
    if (!open) generation++;
    el('deck').hidden = !open;
    el('director').setAttribute('aria-expanded', String(open));
    document.body.classList.toggle('directing', open);
    draw();
    if (open && !take) {
      take = template('orbit', 6 * fps);
      refresh(0);
      guide('已准备 360° 环绕。播放预览，或拖动时间轴编排镜头。');
    }
  }

  el('director').onclick = () => show(el('deck').hidden);
  el('play').onclick = play;
  el('restart').onclick = () => { pause(); seek(0); play(); };
  el('hold').onclick = insertHold;
  el('prev').onclick = () => { pause(); seek(frame - 1); };
  el('next').onclick = () => { pause(); seek(frame + 1); };
  el('scrub').oninput = event => { pause(); seek(+event.target.value); };
  el('apply').onclick = () => {
    const motion = el('motion').value;
    if (motion === 'detail' && camera().zoom >= 100) return guide('已放至最大，请先缩小画面再应用特写。');
    edit(template(motion, take.length), 0);
    if (motion === 'detail') guide('已生成推近、定格、拉回三个阶段。点击「从头」预览。');
  };
  el('aspect').onchange = () => edit({...take, aspect: el('aspect').value});
  el('curve').onchange = () => edit({...take, curve: el('curve').value});
  el('key').onclick = () => {
    const keys = take.keys.filter(key => key.frame !== frame);
    keys.push({...camera(), frame});
    keys.sort((a, b) => a.frame - b.frame);
    edit({...take, keys});
  };
  el('remove').onclick = () => {
    const keys = take.keys.filter(key => key.frame !== frame);
    if (keys.length) edit({...take, keys});
  };
  el('undo').onclick = () => restore(history, future, '已撤销上一次编辑。');
  el('redo').onclick = () => restore(future, history, '已重做上一次编辑。');
  document.addEventListener('keydown', event => {
    if (!take || el('deck').hidden || recording || event.defaultPrevented || event.isComposing ||
        event.altKey || !(event.ctrlKey || event.metaKey) || event.target.isContentEditable ||
        event.target.matches('input:not([type="range"]):not([type="checkbox"]), select, textarea')) return;
    const key = event.key.toLowerCase();
    if (key !== 'z' && key !== 'y') return;
    event.preventDefault();
    el(key === 'y' || event.shiftKey ? 'redo' : 'undo').click();
  });
  el('seconds').onchange = event => {
    const length = event.target.valueAsNumber * fps;
    if (!event.target.validity.valid || !Number.isFinite(length)) {
      event.target.value = take.length / fps;
      return guide('时长应为 1 到 60 秒之间的整数。');
    }
    const rescale = f => Math.round(f * length / take.length);
    const keys = take.keys.map(key => ({...key, frame: rescale(key.frame)}));
    if (keys.some((key, i) => i && key.frame === keys[i - 1].frame)) {
      event.target.value = take.length / fps;
      return guide('缩短后关键帧将重叠，请先删除相邻关键帧。');
    }
    edit({...take, keys, length}, rescale(frame));
  };

  // Validate and copy just the known fields before replacing the active track.
  function parse(text) {
    const {version, fps: rate, length, aspect, curve, keys} = JSON.parse(text);
    if (version !== 1 || rate !== fps || !Object.keys(sizes).includes(aspect) || !Number.isInteger(length) || length % fps ||
        length < fps || length > 60 * fps || !curves.includes(curve) ||
        !Array.isArray(keys) || !keys.length || keys.length > length + 1) throw Error();
    let last = -1;
    const poses = keys.map(key => {
      if (!Number.isInteger(key.frame) || key.frame <= last || key.frame > length ||
          !fields.every(field => Number.isFinite(key[field]) && Math.abs(key[field]) <= 1e6) ||
          key.zoom < .1 || key.zoom > 100) throw Error();
      last = key.frame;
      const {yaw, pitch, zoom, panX, panY} = key;
      return {frame: last, yaw, pitch, zoom, panX, panY};
    });
    return {version, fps, length, aspect, curve, keys: poses};
  }

  el('saveTake').onclick = () => {
    save(new Blob([JSON.stringify(take)], {type:'application/json'}), name() + '.camera.json');
    guide('已保存相机轨道，可搭配其他模型使用。');
  };
  el('loadTake').onclick = () => el('takeFile').click();
  el('takeFile').onchange = event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (file) return loadTake(file);
  };

  async function loadTake(file) {
    if (recording) return guide('正在录制，请先结束录制再载入镜头。');
    // A later edit followed by undo can restore the same take object.
    // Check the generation, not object identity, before applying an async read.
    const token = ++generation;
    let next;
    try {
      if (file.size > 512 * 1024) throw Error();
      next = parse(await file.text());
    } catch {
      if (token === generation) {
        const report = el('deck').hidden ? status : guide;
        report('镜头文件无效或过大，未更改模型和轨道。');
      }
      return;
    }
    if (token !== generation) return;
    if (el('deck').hidden) show(true);
    edit(next, 0);
    guide('镜头已载入。');
  }

  const supported = canvas.captureStream && window.MediaRecorder &&
    MediaRecorder.isTypeSupported('video/webm');
  el('record').disabled = !supported;
  if (!supported) el('record').title = '当前浏览器不支持 WebM 录制';
  function stopRecording(complete) {
    const session = recording;
    recording = null;
    session.complete = complete;
    if (session.recorder.state !== 'inactive') session.recorder.stop();
    session.stream.getTracks().forEach(track => track.stop());
    el('record').textContent = '录制 WebM';
    el('record').classList.remove('active');
    guide(complete ? '录制结束，正在生成文件。' : '录制已取消。');
  }

  el('record').onclick = () => {
    if (recording) return pause();
    generation++;
    pause();
    seek(0);
    let stream;
    try {
      // Use a fixed-size canvas so resizing the UI cannot change encoder dimensions.
      const output = document.createElement('canvas');
      [output.width, output.height] = sizes[take.aspect];
      const ctx = output.getContext('2d', {alpha:false});
      stream = output.captureStream(fps);
      const recorder = new MediaRecorder(stream, {mimeType:'video/webm'});
      const filename = name() + '.webm';
      const chunks = [];
      const session = {stream, recorder, ctx, take, complete:false};
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => {
        session.complete = false;
        if (recording === session) { pause(); guide('录制失败，请减小窗口或更换浏览器。'); }
      };
      recorder.onstop = () => {
        if (!session.complete) return;
        if (chunks.length) save(new Blob(chunks, {type:'video/webm'}), filename);
        if (!recording && take === session.take) guide(chunks.length ? '已生成 WebM 视频。' : '未能录制，请重试。');
      };
      recorder.start();
      recording = session;
      el('record').textContent = '取消录制';
      el('record').classList.add('active');
      guide('正在实时录制，请保持页面可见。');
      play();
    } catch {
      stream?.getTracks().forEach(track => track.stop());
      guide('无法启动 WebM 录制。');
    }
  };

  function capture() {
    if (!recording) return;
    const session = recording;
    const {ctx} = session;
    const {width, height} = ctx.canvas;
    ctx.fillStyle = '#0b202c';
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(canvas, 0, 0, width, height);
    if (session.finishing) {
      session.finishing = false;
      session.stream.getVideoTracks()[0]?.requestFrame?.();
      // Let canvas capture process the last paint. Cancellation still wins.
      animation = requestAnimationFrame(() => {
        if (recording !== session) return;
        stopRecording(true);
        pause();
      });
    }
  }

  // Manual camera changes should never compete with the playback clock.
  for (const type of ['wheel', 'pointerdown']) canvas.addEventListener(type, pause, true);
  for (const id of ['fit', 'plus', 'minus']) el(id).addEventListener('click', pause, true);
  el('preset').addEventListener('change', pause, true);
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
  return {
    resolution: () => take && !el('deck').hidden ? sizes[take.aspect] : null,
    capture,
    loadTake,
    reset() {
      show(false);
      markers.clear();
      history.length = future.length = 0;
      holds = [];
      take = null;
      el('holdSeconds').value = '1';
      el('motion').value = 'orbit';
      el('director').disabled = true;
    },
    ready() {
      el('director').disabled = false;
      if (location.hash === '#studio') show(true);
    }
  };
}

ViMindTheme.watch();
document.getElementById("theme-toggle-btn").addEventListener("click", ViMindTheme.toggle);

function drawSurface() {
  const svg = document.getElementById("surface");
  const mesh = svg.querySelector("#mesh");
  const contours = svg.querySelector("#contours");
  const trace = svg.querySelector("#trace");
  const radius = 8;
  const step = 0.4;

  function project(x, y) {
    const r = Math.hypot(x, y);
    const z = r === 0 ? 1 : Math.sin(r) / r;
    return [230 + 12.5 * (x - y), 157 + 5.75 * (x + y) - 116 * z];
  }

  for (let r = 1; r <= radius; r++) {
    const ring = document.createElementNS(svg.namespaceURI, "ellipse");
    ring.setAttribute("cx", 230);
    ring.setAttribute("cy", 220);
    ring.setAttribute("rx", 12.5 * Math.SQRT2 * r);
    ring.setAttribute("ry", 5.75 * Math.SQRT2 * r);
    contours.append(ring);
  }

  // Paint strips from back to front so each ridge hides the grid behind it.
  let previous;
  for (let j = -20; j <= 20; j++) {
    const row = Array.from({ length: 41 }, (_, i) => project((i - 20) * step, j * step));
    if (previous) {
      const strip = document.createElementNS(svg.namespaceURI, "path");
      const edges = row.map((point, i) => "M" + previous[i] + "L" + point);
      strip.setAttribute("d", "M" + row.join("L") + "L" + previous.slice().reverse().join("L") + "Z" + edges.join(""));
      strip.setAttribute("fill", "var(--bg-main)");
      mesh.append(strip);
    }
    previous = row;
  }

  const [curve, guide, marker, foot] = trace.children;
  const section = Array.from({ length: 121 }, (_, i) => project(i * radius / 120, 0));
  curve.setAttribute("d", "M" + section.join("L"));
  function sample(r) {
    const [x, y] = project(r, 0);
    const base = 220 + 5.75 * r;
    guide.setAttribute("x1", x);
    guide.setAttribute("x2", x);
    guide.setAttribute("y1", y);
    guide.setAttribute("y2", base);
    marker.setAttribute("cx", x);
    marker.setAttribute("cy", y);
    foot.setAttribute("cx", x);
    foot.setAttribute("cy", base);
  }

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const motion = document.getElementById("motion");
  let paused = reduced.matches;
  let phase = Math.PI / 3;
  let lastTime;
  let frame;
  let visible = false;
  function animate(time) {
    phase += (time - (lastTime ?? time)) / 2100;
    lastTime = time;
    sample(radius * (1 - Math.cos(phase)) / 2);
    frame = requestAnimationFrame(animate);
  }
  function resume() {
    cancelAnimationFrame(frame);
    lastTime = undefined;
    if (visible && !paused) frame = requestAnimationFrame(animate);
  }
  svg.addEventListener("pointermove", event => {
    cancelAnimationFrame(frame);
    const bounds = svg.getBoundingClientRect();
    const fraction = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width));
    phase = Math.acos(1 - 2 * fraction);
    sample(radius * fraction);
  });
  svg.addEventListener("pointerleave", resume);
  function setPaused(value) {
    paused = value;
    motion.textContent = paused ? "▶" : "Ⅱ";
    motion.title = paused ? "Play animation" : "Pause animation";
    motion.setAttribute("aria-label", motion.title);
    resume();
  }
  motion.addEventListener("click", () => setPaused(!paused));
  reduced.addEventListener("change", () => setPaused(reduced.matches));
  setPaused(paused);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    resume();
  }).observe(svg);
  sample(2);
}

drawSurface();

async function showAuthor() {
  const byId = id => document.getElementById(id);
  try {
    const response = await fetch((window.VIMIND_API_BASE || "") + "/api/author", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const profile = await response.json();
    for (const key of ["location", "title", "name", "bio"]) {
      byId(key).textContent = profile[key];
    }
    document.title = profile.name + " · ViMind";
    byId("github").href = profile.github;
    if (profile.cv) {
      byId("cv").href = profile.cv;
    } else {
      byId("cv").textContent = "Print / Save as PDF";
      byId("cv").href = "#print";
      byId("cv").onclick = event => {
        event.preventDefault();
        window.print();
      };
    }
    byId("links").hidden = false;
    const work = document.querySelector(".work");
    for (const project of profile.projects) {
      const link = document.createElement("a");
      link.href = project.url;
      link.textContent = project.title + " ↗";
      work.append(link);
    }
    work.hidden = !profile.projects.length;
    const results = document.querySelector(".results");
    for (const achievement of profile.achievements) {
      const paragraph = document.createElement("p");
      const heading = document.createElement("strong");
      heading.textContent = achievement.title;
      paragraph.append(heading, " · ", achievement.description);
      results.append(paragraph);
    }
    results.hidden = !profile.achievements.length;
  } catch {
    byId("bio").textContent = "Could not load the profile. Please reload the page.";
  }
}
showAuthor();

/* Public release refresh for both firmware repositories. */
const liveCatalog = (() => {
  const boards = { mini: "MyboxH743 Mini", "mini-v2": "MyboxH743 Mini v2", "mini-v2-vib": "MyboxH743 Mini v2 Vib", pro: "MyboxH743 Pro" };
  const targets = { mini: "MYBOXH743MINI", "mini-v2": "MYBOXH743MINIV2", "mini-v2-vib": "MYBOXH743MINIV2VIB_BENCH" };
  function normalize(release, firmware) {
    const match = /^myboxh743-(mini-v2-vib|mini-v2|mini|pro)-([0-9]+\.[0-9]+\.[0-9]+)-r([1-9][0-9]*)(?:-(dev|beta))?$/.exec(release.tag_name || "");
    if (release.draft || !match) return null;
    const [, board, version, revision, suffix] = match;
    let assets = (release.assets || []).filter(a => (a.state || "uploaded") === "uploaded").map(a => {
      const lower = a.name.toLowerCase();
      const vehicle = /-(copter|plane|rover)-/.exec(lower)?.[1] || null;
      return { name: a.name, size: a.size || 0, download_count: a.download_count || 0,
        url: a.browser_download_url, vehicle, format: lower.split(".").pop(),
        component: lower.includes("-iomcu-") ? "iomcu" : lower.includes("-bootloader-") ? "bootloader" : vehicle ? "vehicle" : "metadata",
        with_bootloader: lower.includes("with-bootloader") };
    });
    if (firmware === "inav") {
      if (!targets[board]) return null;
      const names = [`inav_${version}_${targets[board]}.hex`, "manifest.json", "SHA256SUMS.txt"];
      if (!names.every(name => assets.some(a => a.name === name))) return null;
      assets = names.map(name => assets.find(a => a.name === name));
      assets[0].component = "firmware";
    }
    const channel = suffix || (release.prerelease ? "beta" : "stable");
    return { firmware, bench_only: firmware === "inav" && channel !== "stable", board, board_name: boards[board],
      version, revision: Number(revision), channel,
      tag: release.tag_name, title: release.name || release.tag_name,
      notes: String(release.body || "").slice(0, 12000),
      published_at: release.published_at || release.created_at, release_url: release.html_url,
      target: release.target_commitish || "", prerelease: Boolean(release.prerelease), assets };
  }
  function compare(a, b) {
    const av = [...a.version.split(".").map(Number), a.revision];
    const bv = [...b.version.split(".").map(Number), b.revision];
    for (let i = 0; i < av.length; i++) if (av[i] !== bv[i]) return bv[i] - av[i];
    return 0;
  }
  async function refresh(catalog, request = fetch) {
    if (catalog.generation) {
      const response = await request("firmware-index.json", {cache: "no-store"});
      if (!response.ok) return null;
      const updated = await response.json();
      return updated.generation === catalog.generation && updated.registry_schema === 1 ? updated : null;
    }
    const sources = { ardupilot: "Artem2817/MYBOXES_Ardupilot", inav: "Artem2817/MYBOXES_INAV" };
    const entries = Object.entries(sources);
    const results = await Promise.allSettled(entries.map(async ([firmware, repo]) => {
      const releases = [];
      for (let page = 1; page <= 20; page++) {
        const response = await request("https://api.github.com/repos/" + repo + "/releases?per_page=100&page=" + page,
          { cache: "no-store", headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(12000) });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const batch = await response.json();
        if (!Array.isArray(batch)) throw new Error("Invalid releases response");
        releases.push(...batch);
        if (batch.length < 100) break;
        if (page === 20) throw new Error("Release pagination limit reached");
      }
      // Recover newly published releases missing from GitHub's general listing.
      const refsResponse = await request("https://api.github.com/repos/" + repo + "/git/matching-refs/tags/myboxh743-",
        { cache: "no-store", headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(12000) });
      if (!refsResponse.ok) throw new Error("HTTP " + refsResponse.status);
      const refs = await refsResponse.json();
      if (!Array.isArray(refs)) throw new Error("Invalid tag refs response");
      const known = new Set(releases.map(r => r.tag_name));
      for (const ref of refs) {
        const tag = String(ref.ref || "").replace(/^refs\/tags\//, "");
        if (known.has(tag) || !/^myboxh743-(mini-v2-vib|mini-v2|mini|pro)-[0-9]+\.[0-9]+\.[0-9]+-r[1-9][0-9]*(?:-(dev|beta))?$/.test(tag)) continue;
        const response = await request("https://api.github.com/repos/" + repo + "/releases/tags/" + encodeURIComponent(tag),
          { cache: "no-store", headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(12000) });
        if (response.status === 404) continue; // A source tag need not have a release.
        if (!response.ok) throw new Error("HTTP " + response.status);
        releases.push(await response.json());
        known.add(tag);
      }
      return releases.map(r => normalize(r, firmware)).filter(Boolean);
    }));
    if (!results.some(r => r.status === "fulfilled")) return null;
    const successful = results.flatMap((r, i) => r.status === "fulfilled" ? [entries[i][0]] : []);
    const merged = new Map(catalog.releases.filter(r => !successful.includes(r.firmware || "ardupilot"))
      .map(r => [(r.firmware || "ardupilot") + ":" + r.tag, r]));
    for (const result of results) if (result.status === "fulfilled") {
      for (const release of result.value) merged.set(release.firmware + ":" + release.tag, release);
    }
    const archived = new Set((catalog.archived_releases || []).map(r => r.firmware + ":" + r.tag));
    return { ...catalog, releases: [...merged.values()]
      .filter(r => !archived.has((r.firmware || "ardupilot") + ":" + r.tag)).sort(compare), live_refresh: { successful,
      failed: entries.map(([firmware]) => firmware).filter(firmware => !successful.includes(firmware)) } };
  }
  return { normalize, compare, refresh };
})();

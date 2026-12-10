/* Update the complete two-board kit atomically; HTML links remain available offline. */
(async () => {
  try {
    const response = await fetch("diagnostic-index.json", { cache: "no-store" });
    if (!response.ok) return;
    const index = await response.json();
    const semver = value => typeof value === "string" && /^\d+\.\d+\.\d+$/.test(value);
    if (index.schema !== 3 || index.protocol !== 3 || !semver(index.version) || !semver(index.application_version)) return;
    const base = "https://github.com/Artem2817/MYBOXES_Diag/releases/download/v" + index.version + "/";
    const safe = value => typeof value === "string" && value.startsWith(base) && /^[A-Za-z0-9_.-]+$/.test(value.slice(base.length));
    const labels = {MyboxH743_mini: "V1", MyboxH743_mini_v2: "V2", MyboxH743_mini_v2_vib: "V2-Vib"};
    const profiles = index.profiles || [];
    if (profiles.length !== 3 || new Set(profiles.map(row => row.profile)).size !== 3) return;
    if (!profiles.every(row => Object.hasOwn(labels, row.profile) && row.role === "dut" && semver(row.version) &&
        row.file === base + "MyboxDut-" + row.version + "-" + labels[row.profile] + "-with-bootloader.hex")) return;
    const tester = index.tester || {};
    if (tester.role !== "tester" || tester.profile !== "MyboxH743_mini_v2" || !semver(tester.version) ||
        tester.file !== base + "MyboxTester-" + tester.version + "-V2-with-bootloader.hex") return;
    if (index.windows_exe !== base + "MyboxDiag-" + index.application_version + "-windows-x64.exe" ||
        !safe(index.bundle?.file)) return;
    const downloads = [...profiles, tester, index.bundle, {file:index.windows_exe, sha256:index.windows_sha256}];
    if (!downloads.every(row => safe(row.file) && /^[0-9a-f]{64}$/.test(row.sha256 || ""))) return;
    for (const row of profiles) document.querySelector('[data-diag-profile="' + row.profile + '"]').href = row.file;
    document.querySelector("#diag-tester-link").href = tester.file;
    document.querySelector("#diag-exe-link").href = index.windows_exe;
    document.querySelector("#diag-bundle-link").href = index.bundle.file;
    document.querySelector("#diag-release-link").href = "https://github.com/Artem2817/MYBOXES_Diag/releases/tag/v" + index.version;
    document.querySelector("#diag-checksums-link").href = base + "SHA256SUMS.txt";
    document.querySelector("#diag-sources-link").href = base + "MYBOXES_Diag-v" + index.version + "-sources.zip";
    document.querySelector("#diag-versions").textContent = "ПК " + index.application_version + " · V2-тестер " +
      tester.version + " · проверяемые платы " + [...new Set(profiles.map(row => row.version))].join(", ") + ". Совместимый комплект.";
  } catch (_) { /* The complete bundled release stays available on fetch/validation failure. */ }
})();

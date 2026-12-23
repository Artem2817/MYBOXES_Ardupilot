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
    const profiles = index.profiles || [];
    if (JSON.stringify(index.supported_dut_profiles) !== '["v2"]' || profiles.length !== 1) return;
    const tester = index.tester || {};
    const validImage = (row, role, name) => row.role === role && row.profile === "MyboxH743_mini_v2" &&
      semver(row.version) && row.bootloader_included === true &&
      row.file === base + "MyboxDiag-" + name + "-Mini-1.2-" + row.version + "-FULL-with-bootloader.hex";
    if (!validImage(profiles[0], "dut", "DUT") || !validImage(tester, "tester", "Tester")) return;
    if (index.windows_exe !== base + "MyboxDiag-" + index.application_version + "-Mini-1.2-Windows-x64.exe" ||
        !safe(index.bundle?.file)) return;
    const downloads = [...profiles, tester, index.bundle, {file:index.windows_exe, sha256:index.windows_sha256}];
    if (!downloads.every(row => safe(row.file) && /^[0-9a-f]{64}$/.test(row.sha256 || ""))) return;
    if (!/^[0-9a-f]{40}$/.test(index.source_commit || "")) return;
    for (const row of profiles) document.querySelector('[data-diag-profile="' + row.profile + '"]').href = row.file;
    document.querySelector("#diag-tester-link").href = tester.file;
    document.querySelector("#diag-exe-link").href = index.windows_exe;
    document.querySelector("#diag-bundle-link").href = index.bundle.file;
    document.querySelector("#diag-release-link").href = "https://github.com/Artem2817/MYBOXES_Diag/releases/tag/v" + index.version;
    document.querySelector("#diag-checksums-link").href = base + "SHA256SUMS.txt";
    document.querySelector("#diag-sources-link").href = "https://github.com/Artem2817/MYBOXES_Diag/tree/" + index.source_commit;
    document.querySelector("#diag-versions").textContent = "ПК " + index.application_version + " · тестер Mini 1.2 " +
      tester.version + " · проверяемая Mini 1.2 " + [...new Set(profiles.map(row => row.version))].join(", ") + ". Совместимый комплект.";
  } catch (_) { /* The complete bundled release stays available on fetch/validation failure. */ }
})();

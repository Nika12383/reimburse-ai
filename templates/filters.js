(() => {
    const search = document.getElementById("claim-search");
    const status = document.getElementById("claim-status");
    const count = document.getElementById("filter-count");
    const empty = document.getElementById("no-matches");
    const list = document.getElementById("claim-list");
    if (!search || !status || !list || !count || !empty) return;
    const claims = Array.from(list.querySelectorAll("[data-claim-status]"));
    function applyFilters() {
        const query = search.value.trim().toLowerCase();
        let shown = 0;
        for (const claim of claims) {
            const match = (!status.value || claim.dataset.claimStatus === status.value)
                && (!query || claim.textContent.toLowerCase().includes(query));
            claim.hidden = !match;
            if (match) shown++;
        }
        count.textContent = shown + " of " + claims.length + " claims";
        empty.hidden = shown !== 0;
    }
    search.addEventListener("input", applyFilters);
    status.addEventListener("change", applyFilters);
    window.addEventListener("pageshow", applyFilters);
    applyFilters();
})();

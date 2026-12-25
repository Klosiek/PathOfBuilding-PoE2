# Importing a poe.ninja character with the Squire's gear

poe.ninja's PoB code (`poe.ninja/poe2/pob/...`) leaves out the Knight's Squire gear. The gear is only in poe.ninja's
character data, so paste the **character page link** into "Import from website":

`https://poe.ninja/poe2/builds/<league>/character/<account>/<name>`

PoB downloads the character data and adds the item set "Squire", linked to Summon Squire.

## When poe.ninja refuses PoB (Response code 403)

poe.ninja protects its character data with Cloudflare, which can refuse PoB. PoB then opens the character page in your
web browser. Copy the data there with the bookmarklet below and paste it into the same import box. PoB shows
"poe.ninja character data is valid (with Squire gear)"; click Import.

One-time setup: create a bookmark named `Copy for PoB` and paste this as its URL:

```
javascript:(async()=>{try{const m=location.pathname.match(/builds\/([^/]+)\/character\/([^/]+)\/([^/?#]+)/);if(!m)throw'open a poe.ninja character page';const h=document.documentElement.innerHTML.replace(/&quot;/g,'"');const v=(h.match(/"version":\[0,"([0-9a-f]+)"\]/)||[])[1]||'latest';const o=(h.match(/"snapshotName":\[0,"([^"]+)"\]/)||[])[1];const d=await fetch(`/api/protected/characters/poe2/builds/${v}/character?account=${m[2]}&name=${m[3]}&overview=${o}`).then(r=>r.json());await navigator.clipboard.writeText(JSON.stringify({name:d.name,pathOfBuildingExport:d.pathOfBuildingExport,squireItems:d.squireItems||[]}));alert('Copied for PoB: '+d.name)}catch(e){alert('Copy for PoB failed: '+e)}})()
```

The bookmarklet asks poe.ninja for the same character data its own page loads, and copies only the PoB code and the
Squire gear (about 50 KB).

// Run with Playwright on NODE_PATH and a local Chromium executable in CHROME_BINARY.
const fs = require("node:fs");
const { createHash } = require("node:crypto");
const path = require("node:path");
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

(async () => {
    const html = path.resolve(process.argv[2]);
    const receipt = path.resolve(process.argv[3]);
    const screenshots = path.dirname(receipt);
    const browser = await chromium.launch({
        headless: true, executablePath: process.env.CHROME_BINARY,
        args: ["--disable-background-networking", "--disable-sync", "--disable-extensions"],
    });
    try {
        const page = await browser.newPage({ viewport: { width: 1420, height: 1010 }, deviceScaleFactor: 1 });
        const faults = [], departures = [];
        page.on("pageerror", err => faults.push(err.message));
        page.on("request", req => { if (!req.url().startsWith("file:")) departures.push(req.url()); });
        await page.goto(pathToFileURL(html).href);
        await page.waitForSelector("article.card");
        const result = await page.evaluate(() => {
            const store = JSON.parse(document.getElementById("study-data").textContent);
            let questions = 0, responses = 0, citations = 0, checkedLines = 0, testedShortcuts = 0;
            const id = key => document.getElementById(key);
            function select(key, value) {
                id(key).value = value;
                id(key).dispatchEvent(new Event("change", { bubbles: true }));
            }
            for (const study of store.panels) {
                select("panel", study.key);
                if (id("question").options.length !== Object.keys(study.questions).length) throw Error("Question count");
                for (const model of study.models) {
                    select("model", model);
                    for (const method of study.methods) {
                        select("right", method);
                        if (id("scores").rows.length !== study.methods.length) throw Error("Score row count");
                        for (const trial of study.trials.filter(r => r.model === model && r.method === method)) {
                            select("question",trial.id); select("repeat",String(trial.repeat));
                            const card = id("answers").lastElementChild;
                            if (id("qtext").textContent !== study.questions[trial.id].text) throw Error("Wrong question");
                            if (card.dataset.method !== method) throw Error("Wrong method");
                            if (card.querySelector(".verdict").textContent !== (trial.pass?"Fully supported":"Missed")) throw Error("Verdict");
                            if (card.querySelectorAll(".claim").length !== trial.facts.length) throw Error("Fact count");
                            if (card.querySelectorAll(".step").length !== trial.actions.length) throw Error("Search count");
                            for (const btn of card.querySelectorAll(".answer .cite")) {
                                btn.click();
                                if (!id("reader").open || id("source-title").textContent !== btn.dataset.reference) throw Error("Source drawer");
                                const ref = /^(.+):L(\d+)(?:[-–]L?(\d+))?$/.exec(btn.dataset.reference);
                                const doc = store.libraries[study.cohort][ref[1]];
                                if (doc) {
                                    const lines = Array.from(id("source-lines").querySelectorAll(".cited-line .original"), l => l.textContent);
                                    const expected = doc.lines.slice(Number(ref[2])-1,Number(ref[3]||ref[2]));
                                    if (JSON.stringify(lines) !== JSON.stringify(expected)) throw Error("Wrong original lines "+btn.textContent);
                                    checkedLines += lines.length;
                                }
                                id("close").click(); citations++;
                            }
                            responses++;
                        }
                        for (const action of ["rescue","loss","fewer","section","governing"]) {
                            if (id(action).disabled || id(action).hidden) continue;
                            id(action).click();
                            const find = m => study.trials.find(t=>t.model===model && t.method===m && t.id===id("question").value && t.repeat===Number(id("repeat").value));
                            const a=find(id("left").value), b=find(method);
                            if (action==="rescue" && (a.pass || !b.pass)) throw Error("Correction shortcut");
                            if (action==="loss" && (!a.pass || b.pass)) throw Error("Regression shortcut");
                            if (action==="fewer" && !(a.pass && b.pass && a.actions.length>b.actions.length)) throw Error("Fewer shortcut");
                            if (action==="section" && !b.actions.some(c=>c.tool==="open_section" && !c.error)) throw Error("Wrong section example");
                            if (action==="governing" && !b.actions.some(c=>c.tool==="inspect_context" && !c.error)) throw Error("Wrong register example");
                            testedShortcuts++;
                        }
                    }
                }
                questions += Object.keys(study.questions).length;
            }
            return {panels:store.panels.length,questionEntries:questions,responses,citations,checkedLines,testedShortcuts};
        });
        await page.goto(pathToFileURL(html).href);
        await page.waitForSelector("article.card");
        await page.screenshot({path:path.join(screenshots,"source-context-desktop.png")});
        await page.waitForFunction(()=>new URLSearchParams(location.hash.slice(1)).has("rep"));
        const examples = await page.locator("#examples a").evaluateAll(links => links.map(a => a.href));
        for (const url of examples) {
            await page.goto(url);
            const expected = new URL(url).hash.substring(1);
            const selections = Object.fromEntries(new URLSearchParams(expected));
            await page.waitForFunction(({panel,model,left,right,q,rep}) =>
                ["panel","model","left","right","question","repeat"].map(id=>document.getElementById(id).value)
                  .every((value,i)=>value===[panel,model,left,right,q,rep][i]), selections);
        }
        await page.goto(examples[0]);
        await page.waitForSelector("article.card");
        const current=page.url();
        await page.reload(); assert.equal(page.url(),current);
        const mobile=await browser.newPage({viewport:{width:390,height:844},deviceScaleFactor:1,isMobile:true,hasTouch:true});
        mobile.on("pageerror", err => faults.push(err.message));
        mobile.on("request", req => { if (!req.url().startsWith("file:")) departures.push(req.url()); });
        await mobile.goto(examples[0]);
        await mobile.waitForSelector("article.card");
        assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"Page overflows phone viewport");
        await mobile.screenshot({path:path.join(screenshots,"source-context-mobile.png")});
        const source=mobile.locator(".answer .cite").first();
        if(await source.count()) {
            await source.click(); assert(await mobile.locator("#reader").evaluate(n=>n.open));
            await mobile.screenshot({path:path.join(screenshots,"source-context-native-citation.png")});
        }
        assert.deepEqual(faults,[]); assert.deepEqual(departures,[]);
        const htmlSHA256=createHash("sha256").update(fs.readFileSync(html)).digest("hex");
        fs.writeFileSync(receipt,JSON.stringify({...result,htmlSHA256,exampleLinks:examples.length,
            clientErrors:0,externalRequests:0,mobileWidth:390},null,2)+"\n");
        console.log(JSON.stringify(result));
    } finally { await browser.close(); }
})().catch(err=>{ console.error(err); process.exitCode=1; });

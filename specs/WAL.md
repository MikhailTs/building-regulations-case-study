Updated: 2026-11-26T01:40:46.924Z

# WAL — Даты действия цитируемого положения

- WAL-Schema: 1
- Checkpoint-ID: 896630d2-f71e-44c0-8dc9-cf5b90c6bcef
- Task: roadmap-effective-dates. Authority: пользователь поручил подготовить спецификацию третьего пункта дорожной карты. Issue / assignment: NONE.
- Scope: `spec://mvp/EFFECTIVE-DATES#summary` и редакционная ссылка из `spec://mvp/SEARCH#roadmap`. Phase: AWAITING_HUMAN_REVIEW.
- Checkout: C:/Users/tsare/workspace/building-regulations-case-study, master, единственный worktree, HEAD b5eeba437da0408a42c75bd49fe0f5c15853bc71. Project fingerprint: UNAVAILABLE. Исключая WAL: staged NONE. Unstaged: specs/modules/mvp/SEARCH.md, src/regulations/{application,http,mcp,search,storage,views}.py, src/regulations/templates/index.html, tests/test_runtime.py. Untracked: specs/modules/mvp/{AMENDMENTS,EFFECTIVE-DATES}.md, src/regulations/{amendments,passages}.py, src/regulations/templates/amendment-editor.js, tests/{test_amendment_editor.mjs,test_amendments.py}.
- Basis (Git blobs): EFFECTIVE-DATES dcd3e52b8998ed1e415676a738e4fdea5ae61ef7. SEARCH 717d59eef2d8c8a357a2f2f59c1c58585ce58686, input c103de8d3b7dad23f60efd1d2f49c2361f4b3771. AMENDMENTS cbe83cc7f8783f6fef3baa3ca4905cf062b7c7e6, METADATA ac96b07db44431fbd2700174fd81808a45689130, README 692e48116068f4f28a1e8010079b1f5e7e19e0ca. Тестовый базис — содержимое рабочего дерева на этом HEAD, включая существующие правки поправок.
- Constraints: specs/SPEC-PROTOCOL.md, статус DRAFT до решения владельца. Границы дат описываются для исторического фрагмента. Исходная задача касается спецификации.
- Verified at Updated on this basis: команды ниже. В SEARCH добавлена только ссылка после исходного текста пункта 3. 60 файлов вне задачи совпали по SHA-256. Outstanding: смысловая приёмка черновика. Blockers: NONE. Pending decision: утверждение нового контракта. Temporary code/spec divergence: NONE.
- Next: владелец рассматривает контракт третьего пункта. Start with: `Get-Content -Raw -Encoding utf8 specs/modules/mvp/EFFECTIVE-DATES.md`. Done when: получено утверждение или замечания по адресам решений.

<details><summary>Команды и результаты проверок на указанном базисе</summary>

```powershell
# Один worktree, ожидаемый состав дерева, ни одного пути с конфликтом.
git worktree list --porcelain
git status --porcelain=v1 --untracked-files=all
git diff --name-only --diff-filter=U
# В diff пункт 2 от предыдущей работы и новая ссылка в пункте 3. Хеши в Basis.
git diff --unified=0 -- specs/modules/mvp/SEARCH.md
git hash-object specs/modules/mvp/EFFECTIVE-DATES.md specs/modules/mvp/SEARCH.md specs/modules/mvp/AMENDMENTS.md specs/common/METADATA.md README.md
# Сравнение SHA-256 до/после: 60 файлов совпали.
git -c core.quotePath=false ls-files --cached --others --exclude-standard | Where-Object { $_ -cnotin @('specs/WAL.md','specs/modules/mvp/SEARCH.md','specs/modules/mvp/EFFECTIVE-DATES.md') } | ForEach-Object { "$((Get-FileHash -LiteralPath $_).Hash)  $_" }
# exit 0, предупреждения LF/CRLF.
git diff --check
git diff --cached --check
# По одному существующему тесту, оба OK.
uv run --no-sync python -m unittest discover -s tests -p test_amendments.py -k test_all_matches_overlap_boundaries_and_unmarked_position -q
uv run --no-sync python -m unittest discover -s tests -p test_search.py -k test_real_baunvo_control_phrases_and_same_page_retrieval -q
# 61 уникальный якорь, все 166 ссылок разрешаются, пять решений содержат обязательные поля.
$ErrorActionPreference='Stop'
$p='specs/modules/mvp/EFFECTIVE-DATES.md'
$draft=Get-Content -Raw -Encoding utf8 $p
$road=Get-Content -Raw -Encoding utf8 specs/modules/mvp/SEARCH.md
if ($draft -cnotmatch '(?m)^- Status: DRAFT\r?$' -or $draft -cnotmatch '(?m)^- Approval authority: владелец проекта\r?$' -or $road -cnotmatch '(?m)^- Status: APPROVED\r?$') { throw 'Status or authority' }
$edited=[regex]::Matches($road,'(?m)^3\. Рядом с цитатой .*spec://mvp/EFFECTIVE-DATES#summary')
if ($edited.Count -ne 1) { throw 'Roadmap pointer' }
$addresses=[Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
$references=@()
foreach ($f in Get-ChildItem specs/common,specs/modules -Recurse -Filter '*.md') {
    $body=Get-Content -Raw -Encoding utf8 $f.FullName
    foreach ($m in [regex]::Matches($body,'\{#([a-z0-9-]+)\}')) {
        if (!$addresses.Add("spec://$($f.Directory.Name)/$($f.BaseName)#$($m.Groups[1].Value)")) { throw "Repeated anchor: $m" }
    }
    $references += [regex]::Matches($body,'spec://[\w/-]+#[\w-]+').Value
}
foreach ($ref in $references) { if (!$addresses.Contains($ref)) { throw $ref } }
foreach ($part in 'scope','evidence','resolution','presentation','lifecycle') {
    $s=[regex]::Match($draft,"(?ms)^## [^\n]*\{#$part\}.*?(?=^## )").Value
    foreach ($field in 'Normative','Rationale','Verification','Alternatives','Reconsider when','Traceability') {
        if ([regex]::Matches($s,"(?m)^\*\*${field}:\*\* .+").Count -ne 1) { throw "$part/$field" }
    }
}
foreach ($m in [regex]::Matches($draft,'(?:src|tests)/[\w/.]+\.py')) { if (!(Test-Path -LiteralPath $m.Value -PathType Leaf)) { throw $m.Value } }
if ($draft -match '(?m)[ \t]+\r?$' -or $draft -match 'state=OPEN severity=BLOCKING' -or [regex]::Matches($draft,'(?m)^## .+').Value[-1].Trim() -cne '## Semantic changelog {#changelog}') { throw 'Draft metadata or formatting' }
"$($addresses.Count) unique anchors; $($references.Count) references resolved; 5 decisions checked"
```

</details>

// SPDX-License-Identifier: GPL-3.0-or-later
import { h, fill, icon, phone, keep, go, home, screen, tabs, sheet, confirm, toast, ib, button, card, pad, head, row, toggle, field, input, search, chip, picker, choose, progress, empty, size } from './kit/kit.js'

let s = { packs: [] }
const many = (n, one, more = one + 's') => `${n.toLocaleString('en')} ${n === 1 ? one : more}`
const pic = (tex, pack) => h('img.tex', { src: `/~/tex?t=${encodeURIComponent(tex)}${pack ? '&pack=' + encodeURIComponent(pack) : ''}&v=${s.version}`, loading: 'lazy', alt: '',
  onload: e => { const i = e.target; if (i.naturalHeight > i.naturalWidth && i.naturalHeight % i.naturalWidth === 0) i.classList.add('strip') }, onerror: e => e.target.style.visibility = 'hidden' })
const badge = p => p.icon ? h('img', { src: '/~/icon?pack=' + encodeURIComponent(p.id), alt: '' }) : icon('texture')
const bar = now => tabs([['Packs', 'layers', packsTab], ['Textures', 'grid_view', texturesTab], ['Make', 'check_circle', makeTab]], now)

// ---------------------------------------------------------------- packs

function packsTab() {
  const list = h('div.gap')
  const draw = () => {
    if (!s.packs.length) return fill(list, empty('layers', 'One pack out of many', 'Add two or more texture packs, then choose which textures to take from each.'), buttons())
    fill(list, buttons(), s.packs.length > 1 && h('div.dim.side', 'The top pack wins where two have the same texture.'),
      card(s.packs.map((p, i) => h('div.row.pack', h('span.badge', badge(p)), h('button.mid', { onclick: () => more(p, i) }, h('div.name', p.name),
        h('div.dim', [many(p.textures, 'texture'), p.made_for].filter(Boolean).join(' · ')), !p.fits && h('div.warn', `Not made for ${s.version}`)),
      h('div.arrows', h('button', { 'aria-label': 'Up', disabled: !i, onclick: () => to(p, i - 1) }, icon('arrow_upward')), h('button', { 'aria-label': 'Down', disabled: i === s.packs.length - 1, onclick: () => to(p, i + 1) }, icon('arrow_downward')))))))
  }
  const to = async (p, i) => { s = await phone.call('move', { id: p.id, to: i }); draw() }
  const buttons = () => h('div.buttons', button('From this phone', async () => {
    const files = await phone.pick(['application/zip', 'application/x-zip-compressed', 'application/octet-stream'], true)
    if (files.length) { s = await phone.call('add', { files }); draw() }
  }, { kind: 'tonal', icon: 'folder_open' }), button('Find packs', find, { icon: 'search' }))
  const more = (p, i) => {
    const m = sheet(p.name, p.about && h('div.dim', p.about), card(
      i > 0 && row({ icon: 'arrow_upward', name: 'Put on top', end: null, onclick: () => { m.close(); to(p, 0) } }),
      row({ icon: 'delete', name: 'Remove', end: null, onclick: async () => { m.close(); s = await phone.call('remove', { id: p.id }); draw() } })))
  }
  home(screen({ title: 'Texture packs', big: true, tabs: bar('Packs'), returned: draw }, list))
  draw()
}

function find() {
  const list = h('div'), foot = h('div')
  let turn = 0, next = 0, text = '', busy = false
  const more = async fresh => {
    if (busy && !fresh) return
    const me = ++turn
    busy = true
    if (fresh) { next = 0; fill(list) }
    fill(foot, h('div', { style: { padding: '20px 40px' } }, progress(null)))
    try {
      const got = await phone.call('modrinth_search', { text, offset: next })
      if (me !== turn) return
      next = got.next < got.total ? got.next : null
      list.append(...got.hits.map(line))
      fill(foot, !got.hits.length && !list.children.length && empty('search', 'Nothing found', `for Minecraft ${s.version}`))
    } catch (e) {
      if (me === turn) fill(foot, empty('wifi', e.message, '', button('Try again', () => more(true), { icon: 'refresh' })))
    } finally { if (me === turn) busy = false }
  }
  const line = p => {
    const end = h('span'), get = ib('download', 'Get ' + p.title, async () => {
      const ring = progress(null); ring.style.width = '46px'; fill(end, ring)
      const off = phone.on('getting', g => g.id === p.id && ring.set(g.part))
      try { s = await phone.call('modrinth_get', { id: p.id }); fill(end, h('span.got', icon('check'))); toast(s.exact ? `${p.title} added` : `${p.title} added. It isn’t made for ${s.version}, so some textures may be missing.`) } catch (e) { fill(end, get); throw e } finally { off() }
    })
    fill(end, get)
    return h('div.row.hit', h('span.badge', p.icon ? h('img', { src: p.icon, alt: '', loading: 'lazy', onerror: e => e.target.remove() }) : icon('texture')),
      h('div.mid', h('div.name', p.title), h('div.dim.two', p.about), h('div.dim', `${p.downloads.toLocaleString('en')} downloads`)), end)
  }
  let wait
  const page = go(screen({ title: 'Find packs' }, search('Search Modrinth', v => { text = v; clearTimeout(wait); wait = setTimeout(() => more(true), 350) }),
    h('div.dim.side', `Texture packs from Modrinth, for Minecraft ${s.version}`), h('div.card', list), foot))
  page.body.addEventListener('scroll', () => { const b = page.body; if (next && b.scrollTop + b.clientHeight > b.scrollHeight - 700) more() })
  more(true)
}

// ---------------------------------------------------------------- textures

let category = '', clash = false, text = ''
function texturesTab() {
  if (!s.packs.length) return void home(screen({ title: 'Textures', big: true, tabs: bar('Textures') }, empty('grid_view', 'No textures yet', 'Add a texture pack first.', button('Add packs', packsTab))))
  const chips = h('div.chips.line'), grid = h('div.grid'), count = h('div.dim.side')
  let now = [], shown = 0
  const more = () => { for (const end = Math.min(now.length, shown + 90); shown < end; shown++) grid.append(tile(now[shown])) }
  const tile = t => {
    const el = h('button.tile', { class: t[3] ? 'picked' : '', onclick: () => pick(t, el) }, h('span.frame', pic(t[0]), t[4] > 1 && h('i', t[4])), h('span.label', t[1]))
    return el
  }
  const draw = async () => {
    const got = await phone.call('textures', { category, text, clash })
    now = got.list; shown = 0
    fill(chips, chip('All', !category, () => { category = ''; draw() }), got.categories.map(c => chip(c, c === category, () => { category = c; draw() })))
    count.textContent = many(now.length, 'texture') + (clash ? ' that more than one pack has' : '')
    fill(grid); more()
    if (!now.length) fill(grid, empty('search', 'Nothing here', clash ? 'No two packs have the same texture here.' : 'Try another word.'))
  }
  const pick = async (t, el) => {
    const o = await phone.call('one', { tex: t[0] })
    const use = async id => {
      await phone.call('pick', { texs: [t[0]], id }); m.close()
      const [n] = (await phone.call('textures', { category: '', text: t[0] })).list.filter(x => x[0] === t[0])
      const i = now.indexOf(t); if (i >= 0) now[i] = n
      const again = tile(n); again.querySelector('img').src += '&n=' + Date.now(); el.replaceWith(again)
    }
    const big = (id, name) => h('button.choice', { class: o.now === id ? 'on' : '', onclick: () => use(id) }, h('span.frame', pic(t[0], id)), h('span', name))
    const m = sheet(t[1][0].toUpperCase() + t[1].slice(1), h('div.choices', o.packs.map(p => big(p.id, p.name)), o.default ? big('default', 'Minecraft’s own') : h('button.choice', { class: o.now === 'default' ? 'on' : '', onclick: () => use('default') }, h('span.frame', icon('block')), h('span', 'Minecraft’s own'))),
      o.picked && button('Back to the top pack', () => use(null), { kind: 'plain wide' }),
      !o.default && !s.default && button('Show Minecraft’s own textures', async () => { m.close(); await defaults() }, { kind: 'plain wide' }))
  }
  const all = async () => {
    const texs = now.map(t => t[0])
    const id = await choose(`For ${texs.length === 1 ? 'this texture' : `these ${texs.length.toLocaleString('en')} textures`}, use`, [...s.packs.map(p => [p.id, p.name]), ['default', 'Minecraft’s own'], ['', 'The top pack that has it']], '')
    if (id === undefined) return
    const n = await phone.call('pick', { texs, id: id || null })
    toast(`Changed ${many(n, 'texture')}`); draw()
  }
  let wait
  const page = home(screen({ title: 'Textures', big: true, tabs: bar('Textures'), actions: [ib('tune', 'Show', () => {
    const m = sheet('Show', card(toggle('Only where packs differ', clash, v => { clash = v; draw() }, `${many(s.clash, 'texture')} in more than one pack`)),
      !s.default && button('Get Minecraft’s own textures', () => { m.close(); defaults() }, { kind: 'tonal wide', icon: 'download' }))
  }), ib('category', 'Use one pack for all of these', all)] },
  search('Search textures', v => { text = v; clearTimeout(wait); wait = setTimeout(draw, 250) }, text), chips, count, grid))
  page.body.addEventListener('scroll', () => { const b = page.body; if (b.scrollTop + b.clientHeight > b.scrollHeight - 800) more() })
  draw()
}
async function defaults() {
  if (!await confirm('Get Minecraft’s own textures?', `To show them next to your packs’, this downloads Minecraft ${s.version} from Mojang (about 30 MB). They’re never put in your pack.`, 'Download')) return
  const p = progress(null), m = sheet('Getting Minecraft’s own textures', p), off = phone.on('getting', g => g.id === 'default' && p.set(g.part))
  try { s = await phone.call('get_default'); toast('Done. They show up when you tap a texture.') } finally { off(); m.close() }
}

// ---------------------------------------------------------------- making it

function makeTab() {
  if (!s.packs.length) return void home(screen({ title: 'Make the pack', big: true, tabs: bar('Make') }, empty('check_circle', 'Nothing to make yet', 'Add texture packs first.', button('Add packs', packsTab))))
  let name = keep.get('name', 'My pack')
  const out = h('div')
  const make = async () => {
    const p = progress(0), off = phone.on('making', v => p.set(v))
    fill(out, pad(h('div', `Making ${name}…`), p, button('Stop', () => phone.call('stop'), { kind: 'plain small' })))
    try {
      const r = await phone.call('make', { name })
      if (!r) return fill(out)
      fill(out, h('div.card.pad.gap.soft', h('div.title', `${r.saved.name} is ready`), h('div', `${size(r.size)}, in ${r.saved.where}.`),
        h('div.dim', 'For Minecraft: Java Edition. Put it in the “resourcepacks” folder, on your computer or in your phone’s Java launcher.'),
        button('Share', () => phone.share({ uri: r.saved.uri, mime: r.saved.mime }), { kind: 'wide', icon: 'share' })))
      out.scrollIntoView({ behavior: 'smooth' })
    } catch (e) { fill(out); throw e } finally { off() }
  }
  home(screen({ title: 'Make the pack', big: true, tabs: bar('Make') },
    pad(field('Name', input(name, v => { name = v; keep.set('name', v) }, { maxLength: 60 })),
      field('Minecraft version', picker('Minecraft version', s.versions, s.version, async v => { s = await phone.call('version', { v }); makeTab() }))),
    card(s.packs.map(p => row({ image: badge(p), name: p.name, about: !p.fits && `Made for ${p.made_for}` }))),
    h('div.dim.side', `${many(s.textures, 'texture')}, ${s.picked ? many(s.picked, 'one', '') .replace('one', '').trim() + ' picked by hand' : 'the top pack wins'}. The packs’ makers are named inside, in credits.txt.`),
    button('Make the pack', make, { kind: 'wide', icon: 'check' }), out))
}

phone.on('shared', async x => { if (x.files) { s = await phone.call('add', { files: x.files }); packsTab(); toast('Added') } })
export const started = phone.call('start').then(x => { s = x; packsTab() })

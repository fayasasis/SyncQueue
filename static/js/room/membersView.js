// Members panel + host role menu (FR-7.1, §7.11).
import { api } from "../core/api.js";
import { $, clone, h, paintColor, toastError } from "../core/dom.js";

const ROLE_LABEL = { HOST: "Host", CO_DJ: "Co-DJ", LISTENER: "Listener" };

export function mountMembers({ store, code, sync, confirm }) {
  const list = $("#members");
  const count = $("#people-count");
  let openMenuFor = null;

  async function setRole(member, role) {
    if (role === "HOST" && !(await confirm(`Make ${member.display_name} the host?`, "You will become a Co-DJ."))) return;
    try {
      await api.patch(`/api/rooms/${code}/members/${member.user_id}/role/`, { role });
      openMenuFor = null;
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  function menu(member) {
    const actions = [];
    if (member.role === "LISTENER") actions.push(["Promote to Co-DJ", "CO_DJ"]);
    if (member.role === "CO_DJ") actions.push(["Demote to listener", "LISTENER"]);
    if (member.role !== "HOST") actions.push(["Make host", "HOST"]);
    return h(
      "div",
      { class: "member-menu", role: "group", "aria-label": `Options for ${member.display_name}` },
      actions.map(([label, role]) =>
        h("button", { class: "btn btn-ghost", type: "button", onclick: () => setRole(member, role) }, label),
      ),
    );
  }

  function render() {
    const { members = [], me } = store.get();
    const active = members.filter((m) => m.active).length;
    count.textContent = `${active} active · ${members.length}`;
    const isHost = me?.role === "HOST";
    const nodes = [];
    for (const m of members) {
      const li = clone("member-tpl");
      li.classList.toggle("inactive", !m.active);
      paintColor($(".avatar-dot", li), m.avatar_color);
      $(".avatar-dot", li).title = m.active ? "Active" : "Away";
      $(".m-name", li).textContent = `${m.display_name}${m.user_id === me?.user_id ? " (you)" : ""}`;
      const role = $(".m-role", li);
      role.textContent = ROLE_LABEL[m.role] ?? m.role;
      role.classList.toggle("chip-accent", m.role === "HOST");
      role.classList.toggle("chip-teal", m.role === "CO_DJ");
      const menuBtn = $(".m-menu", li);
      menuBtn.hidden = !isHost || m.user_id === me?.user_id;
      menuBtn.setAttribute("aria-label", `Options for ${m.display_name}`);
      menuBtn.setAttribute("aria-expanded", String(openMenuFor === m.user_id));
      menuBtn.addEventListener("click", () => {
        openMenuFor = openMenuFor === m.user_id ? null : m.user_id;
        render();
      });
      nodes.push(li);
      if (openMenuFor === m.user_id && isHost) nodes.push(h("li", {}, menu(m)));
    }
    list.replaceChildren(...nodes);
  }

  store.subscribe((s) => s.members, render, { immediate: true });
  store.subscribe((s) => s.me?.role, render);
}

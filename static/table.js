// A table with search, filters, sorting by any column and pages. All text is set with textContent.
function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

/**
 * columns: [{ label, value(item) -> text, key(item) -> sort value, cell?(item) -> node }]
 * filters: [{ label, options: [[value, text]], test(item, value) }]
 */
export function createTable(container, { columns, filters = [], noun, empty, sort = 0, descending = true }) {
  let items = [];
  let page = 0;
  let size = 15;
  let query = "";
  let order = { column: sort, descending };
  const chosen = filters.map(() => "");

  const toolbar = make("div", undefined, "toolbar");
  const search = make("input", undefined, "search");
  search.type = "search";
  search.placeholder = `Search ${noun}…`;
  search.setAttribute("aria-label", `Search ${noun}`);
  search.addEventListener("input", () => { query = search.value.trim().toLowerCase(); page = 0; draw(); });
  toolbar.append(search);
  filters.forEach((filter, index) => {
    const select = make("select");
    select.setAttribute("aria-label", filter.label);
    for (const [value, text] of [["", filter.label], ...filter.options]) {
      const option = make("option", text);
      option.value = value;
      select.append(option);
    }
    select.addEventListener("change", () => { chosen[index] = select.value; page = 0; draw(); });
    toolbar.append(select);
  });
  const count = make("span", "", "count");
  toolbar.append(count);

  const table = make("table", undefined, "data");
  const head = make("thead");
  const headRow = make("tr");
  const headings = columns.map((column, index) => {
    const cell = make("th");
    if (!column.key) {
      cell.textContent = column.label;
    } else {
      const button = make("button", column.label);
      button.type = "button";
      button.addEventListener("click", () => {
        order = { column: index, descending: order.column === index ? !order.descending : true };
        page = 0;
        draw();
      });
      cell.append(button);
    }
    headRow.append(cell);
    return cell;
  });
  head.append(headRow);
  const body = make("tbody");
  table.append(head, body);

  const pager = make("div", undefined, "pager");
  const sizes = make("select");
  sizes.setAttribute("aria-label", "Rows per page");
  for (const value of [10, 15, 30, 100]) {
    const option = make("option", `${value} per page`);
    option.value = value;
    option.selected = value === size;
    sizes.append(option);
  }
  sizes.addEventListener("change", () => { size = Number(sizes.value); page = 0; draw(); });
  const previous = make("button", "← Previous");
  const next = make("button", "Next →");
  const where = make("span");
  previous.type = next.type = "button";
  previous.addEventListener("click", () => { page -= 1; draw(); });
  next.addEventListener("click", () => { page += 1; draw(); });
  pager.append(sizes, previous, where, next);

  const scroller = make("div", undefined, "scroller");
  scroller.append(table);
  container.replaceChildren(toolbar, scroller, pager);

  function draw() {
    const found = items.filter((item) =>
      filters.every((filter, index) => !chosen[index] || filter.test(item, chosen[index]))
      && (!query || columns.some((column) => column.value && String(column.value(item)).toLowerCase().includes(query))));
    const { key } = columns[order.column];
    found.sort((a, b) => {
      const left = key(a);
      const right = key(b);
      const result = typeof left === "string" ? left.localeCompare(right, "hi") : left - right;
      return order.descending ? -result : result;
    });
    headings.forEach((cell, index) => {
      if (index === order.column) cell.setAttribute("aria-sort", order.descending ? "descending" : "ascending");
      else cell.removeAttribute("aria-sort");
    });
    const pages = Math.max(1, Math.ceil(found.length / size));
    page = Math.min(Math.max(0, page), pages - 1);
    body.replaceChildren(...found.slice(page * size, (page + 1) * size).map((item) => {
      const row = make("tr");
      for (const column of columns) {
        const cell = make("td", undefined, column.value ? "" : "actions");
        cell.dataset.label = column.label;
        const content = column.cell ? column.cell(item) : column.value(item);
        cell.append(content);
        row.append(cell);
      }
      return row;
    }));
    if (!found.length) {
      const cell = make("td", items.length ? "Nothing matches your search" : empty, "empty");
      cell.colSpan = columns.length;
      const row = make("tr");
      row.append(cell);
      body.append(row);
    }
    count.textContent = found.length === items.length ? `${items.length} ${noun}` : `${found.length} of ${items.length} ${noun}`;
    where.textContent = `Page ${page + 1} of ${pages}`;
    previous.disabled = page === 0;
    next.disabled = page >= pages - 1;
  }

  return { update(newItems) { items = newItems; draw(); } };
}

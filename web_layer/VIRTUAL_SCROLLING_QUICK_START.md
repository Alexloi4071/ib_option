# Virtual Scrolling Quick Start Guide

## What is Virtual Scrolling?

Virtual scrolling is a performance optimization technique that only renders visible table rows, dramatically improving performance for large datasets.

## When to Use

✅ **Use virtual scrolling when:**
- Table has more than 100 rows
- Users need to scroll through large datasets
- Performance is critical

❌ **Don't use virtual scrolling when:**
- Table has fewer than 100 rows
- All rows need to be visible at once (e.g., for printing)
- Rows have variable heights

## Quick Start

### 1. Basic Setup

```javascript
// Include the script in your HTML
<script src="/static/js/virtual-scroller.js"></script>

// In your JavaScript
const table = document.querySelector('#myTable');
const data = [
  { id: 1, name: 'Row 1', value: 100 },
  { id: 2, name: 'Row 2', value: 200 },
  // ... 500 more rows
];

// Create scroller
const scroller = createVirtualScroller(
  table,
  data,
  (rowData, index) => {
    const row = document.createElement('tr');
    
    const idCell = document.createElement('td');
    idCell.textContent = rowData.id;
    row.appendChild(idCell);
    
    const nameCell = document.createElement('td');
    nameCell.textContent = rowData.name;
    row.appendChild(nameCell);
    
    const valueCell = document.createElement('td');
    valueCell.textContent = rowData.value;
    row.appendChild(valueCell);
    
    return row;
  }
);
```

### 2. HTML Structure

Your table must have this structure:

```html
<table class="table-modern" id="myTable">
  <thead>
    <tr>
      <th>ID</th>
      <th>Name</th>
      <th>Value</th>
    </tr>
  </thead>
  <tbody>
    <!-- Rows will be rendered here -->
  </tbody>
</table>
```

### 3. Update Data

```javascript
// When data changes
const newData = fetchNewData();
scroller.update(newData);
```

### 4. Cleanup

```javascript
// When table is removed or no longer needed
scroller.destroy();
```

## Configuration Options

```javascript
const scroller = new VirtualScroller(table, {
  rowHeight: 40,      // Height of each row (must be consistent)
  bufferSize: 10,     // Extra rows to render (higher = smoother, lower = faster)
  threshold: 100      // Minimum rows to enable virtual scrolling
});
```

## Common Patterns

### Pattern 1: Financial Data Table

```javascript
function renderFinancialRow(data, index) {
  const row = document.createElement('tr');
  
  // Date
  const dateCell = document.createElement('td');
  dateCell.textContent = data.date;
  row.appendChild(dateCell);
  
  // Price with color coding
  const priceCell = document.createElement('td');
  priceCell.className = 'text-right';
  priceCell.textContent = data.price.toFixed(2);
  row.appendChild(priceCell);
  
  // Change with color
  const changeCell = document.createElement('td');
  changeCell.className = data.change >= 0 ? 'text-success' : 'text-danger';
  changeCell.textContent = `${data.change >= 0 ? '+' : ''}${data.change.toFixed(2)}%`;
  row.appendChild(changeCell);
  
  return row;
}

const scroller = createVirtualScroller(
  '#priceTable',
  priceData,
  renderFinancialRow,
  { rowHeight: 45 }
);
```

### Pattern 2: Multi-Column Table

```javascript
function renderMultiColumnRow(data, index) {
  const row = document.createElement('tr');
  
  // Dynamically create cells from data
  Object.values(data).forEach((value, i) => {
    const cell = document.createElement('td');
    
    // Apply alignment based on data type
    if (typeof value === 'number') {
      cell.className = 'text-right';
      cell.textContent = value.toFixed(2);
    } else {
      cell.textContent = value;
    }
    
    row.appendChild(cell);
  });
  
  return row;
}
```

### Pattern 3: With Action Buttons

```javascript
function renderRowWithActions(data, index) {
  const row = document.createElement('tr');
  
  // Data cells
  const nameCell = document.createElement('td');
  nameCell.textContent = data.name;
  row.appendChild(nameCell);
  
  // Actions cell
  const actionsCell = document.createElement('td');
  actionsCell.className = 'table-actions';
  
  const editBtn = document.createElement('button');
  editBtn.className = 'btn-action';
  editBtn.innerHTML = '<i class="fas fa-edit"></i>';
  editBtn.onclick = () => editRow(data.id);
  
  const deleteBtn = document.createElement('button');
  deleteBtn.className = 'btn-action btn-danger';
  deleteBtn.innerHTML = '<i class="fas fa-trash"></i>';
  deleteBtn.onclick = () => deleteRow(data.id);
  
  actionsCell.appendChild(editBtn);
  actionsCell.appendChild(deleteBtn);
  row.appendChild(actionsCell);
  
  return row;
}
```

## Debugging

### Check if Virtual Scrolling is Active

```javascript
const state = scroller.getState();
console.log('Virtual scrolling enabled:', state.isEnabled);
console.log('Total rows:', state.totalRows);
console.log('Visible rows:', state.visibleRows);
```

### Common Issues

**Issue:** Rows not rendering
```javascript
// Check tbody exists
console.log('tbody:', table.querySelector('tbody'));

// Check data
console.log('Data length:', data.length);
```

**Issue:** Scroll jumps
```javascript
// Measure actual row height
const firstRow = table.querySelector('tbody tr');
const actualHeight = firstRow?.offsetHeight;
console.log('Expected height:', scroller.rowHeight);
console.log('Actual height:', actualHeight);

// Update if different
scroller.rowHeight = actualHeight;
scroller.update(data);
```

## Performance Tips

1. **Keep row rendering simple** - Complex DOM operations slow down scrolling
2. **Use CSS classes** - Faster than inline styles
3. **Avoid expensive calculations** - Pre-calculate values in data
4. **Reduce buffer size** - If memory is constrained
5. **Use GPU acceleration** - Already enabled in CSS

## Testing

Test your virtual scrolling implementation:

```javascript
// Test with different data sizes
const testSizes = [50, 100, 500, 1000];

testSizes.forEach(size => {
  const testData = generateTestData(size);
  scroller.update(testData);
  
  const state = scroller.getState();
  console.log(`${size} rows:`, {
    enabled: state.isEnabled,
    visible: state.visibleRows
  });
});
```

## Integration Checklist

- [ ] Include `virtual-scroller.js` in HTML
- [ ] Table has `<thead>` and `<tbody>`
- [ ] All rows have consistent height
- [ ] Row renderer function created
- [ ] Data array prepared
- [ ] Virtual scroller initialized
- [ ] Update method called when data changes
- [ ] Destroy method called on cleanup
- [ ] Tested with large dataset (500+ rows)
- [ ] Verified smooth scrolling
- [ ] Checked memory usage

## Need Help?

- See full documentation: `VIRTUAL_SCROLLING_IMPLEMENTATION.md`
- Check test examples: `tests/virtual-scrolling.test.js`
- Review implementation: `static/js/virtual-scroller.js`

## Example: Complete Implementation

```javascript
// 1. Prepare data
const stockData = fetchStockData(); // Returns array of 500+ items

// 2. Define row renderer
function renderStockRow(stock, index) {
  const row = document.createElement('tr');
  row.setAttribute('data-stock-id', stock.id);
  
  // Symbol
  const symbolCell = document.createElement('td');
  symbolCell.innerHTML = `<strong>${stock.symbol}</strong>`;
  row.appendChild(symbolCell);
  
  // Price
  const priceCell = document.createElement('td');
  priceCell.className = 'text-right';
  priceCell.textContent = `$${stock.price.toFixed(2)}`;
  row.appendChild(priceCell);
  
  // Change
  const changeCell = document.createElement('td');
  changeCell.className = stock.change >= 0 ? 'text-success' : 'text-danger';
  changeCell.innerHTML = `
    <i class="fas fa-arrow-${stock.change >= 0 ? 'up' : 'down'}"></i>
    ${stock.change >= 0 ? '+' : ''}${stock.change.toFixed(2)}%
  `;
  row.appendChild(changeCell);
  
  // Volume
  const volumeCell = document.createElement('td');
  volumeCell.className = 'text-right';
  volumeCell.textContent = stock.volume.toLocaleString();
  row.appendChild(volumeCell);
  
  return row;
}

// 3. Create virtual scroller
const stockTable = document.querySelector('#stockTable');
const scroller = createVirtualScroller(
  stockTable,
  stockData,
  renderStockRow,
  {
    rowHeight: 48,
    bufferSize: 15,
    threshold: 100
  }
);

// 4. Update on data refresh
setInterval(() => {
  const updatedData = fetchStockData();
  scroller.update(updatedData);
}, 5000);

// 5. Cleanup on page unload
window.addEventListener('beforeunload', () => {
  scroller.destroy();
});
```

---

**Ready to implement?** Start with the basic setup and gradually add features as needed!

document.addEventListener('DOMContentLoaded', () => {
    const dropZone = document.getElementById('drop-zone');
    const fileInput = document.getElementById('file-upload');
    const fileNameContainer = document.getElementById('file-name-container');
    const fileNameDisplay = document.getElementById('file-name-display');
    const removeFileBtn = document.getElementById('remove-file-btn');
    const runBtn = document.getElementById('run-btn');
    const spinner = document.getElementById('loading-spinner');
    const dashboardContent = document.getElementById('dashboard-content');
    const criticalAlertsSection = document.getElementById('critical-alerts-section');
    
    // Pagination state
    let currentPage = 1;
    const rowsPerPage = 10;
    let currentRecords = [];

    let selectedFile = null;

    // Drag & Drop Handling
    dropZone.addEventListener('click', () => fileInput.click());

    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('border-electric-500', 'bg-black/40');
    });

    dropZone.addEventListener('dragleave', (e) => {
        e.preventDefault();
        dropZone.classList.remove('border-electric-500', 'bg-black/40');
    });

    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('border-electric-500', 'bg-black/40');
        if (e.dataTransfer.files.length) {
            const file = e.dataTransfer.files[0];
            if (isValidFile(file)) handleFile(file);
            else alert("Please upload a valid Excel or CSV file.");
        }
    });

    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length) {
            const file = e.target.files[0];
            if (isValidFile(file)) handleFile(file);
            else alert("Please upload a valid Excel or CSV file.");
        }
    });
    
    function isValidFile(file) {
        const validTypes = ['application/vnd.ms-excel', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'text/csv'];
        return validTypes.includes(file.type) || file.name.endsWith('.csv') || file.name.endsWith('.xlsx') || file.name.endsWith('.xls');
    }

    function handleFile(file) {
        selectedFile = file;
        fileNameDisplay.textContent = file.name;
        fileNameContainer.classList.remove('hidden');
        setTimeout(() => {
            fileNameContainer.classList.remove('opacity-0', 'translate-y-2');
        }, 10);
        runBtn.disabled = false;
    }
    
    removeFileBtn.addEventListener('click', () => {
        selectedFile = null;
        fileInput.value = '';
        fileNameContainer.classList.add('opacity-0', 'translate-y-2');
        setTimeout(() => {
            fileNameContainer.classList.add('hidden');
        }, 300);
        runBtn.disabled = true;
    });

    // Run Detection
    runBtn.addEventListener('click', async () => {
        if (!selectedFile) return;

        // UI Loading State
        runBtn.disabled = true;
        spinner.classList.remove('hidden');
        runBtn.querySelector('span').textContent = 'Processing...';

        try {
            // Real backend integration
            const formData = new FormData();
            formData.append('file', selectedFile);
            const res = await fetch('/api/detect-anomalies', { method: 'POST', body: formData });
            const data = await res.json();
            
            if (data.error) {
                alert(data.error);
                throw new Error(data.error);
            }
            
            // Simulating processing delay
            await new Promise(resolve => setTimeout(resolve, 2500)); 
            
            // Update the state
            currentRecords = data.records;
            populateDashboard(data);

            // Show Dashboard with animation
            dashboardContent.classList.remove('hidden');
            // Allow display:block to apply before animating opacity
            requestAnimationFrame(() => {
                setTimeout(() => {
                    dashboardContent.classList.remove('opacity-0', 'translate-y-8');
                    // Smooth scroll to results
                    dashboardContent.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }, 50);
            });

        } catch (error) {
            alert('Error processing file.');
            console.error(error);
        } finally {
            runBtn.disabled = false;
            runBtn.querySelector('span').textContent = 'Run Anomaly Detection';
            spinner.classList.add('hidden');
        }
    });

    let lineChart, barChart;

    function populateDashboard(data) {
        // Run number animations
        animateValue("kpi-records", 0, data.totalRecords, 1000);
        animateValue("kpi-anomalies", 0, data.totalAnomalies, 1000);
        animateValue("kpi-critical", 0, data.criticalAlerts, 1000);
        animateValue("kpi-healthy", 0, data.healthyChargers, 1000);

        // Render sections
        initCharts(data.records);
        renderTable(data.records);
        setupPagination(data.records);
        
        // Render Critical Alerts
        const criticals = data.records.filter(r => r.severity === 'CRITICAL');
        if (criticals.length > 0) {
            criticalAlertsSection.classList.remove('hidden');
            renderCriticalCards(criticals.reverse().slice(0, 6)); // Show latest 6 critical
        } else {
            criticalAlertsSection.classList.add('hidden');
        }
    }

    function initCharts(records) {
        // Group by hour for line chart
        const hourlyData = {};
        records.forEach(r => {
            const hour = r.timestamp.slice(11, 13) + ':00';
            if (!hourlyData[hour]) hourlyData[hour] = [];
            hourlyData[hour].push(parseFloat(r.score));
        });

        const labels = Object.keys(hourlyData).slice(-12); // Last 12 hours
        const scores = labels.map(l => {
            const vals = hourlyData[l];
            return (vals.reduce((a,b)=>a+b,0) / vals.length).toFixed(3);
        });

        // Line Chart
        const lineCtx = document.getElementById('lineChart').getContext('2d');
        if (lineChart) lineChart.destroy();
        
        Chart.defaults.color = '#9ca3af';
        Chart.defaults.font.family = "'Inter', sans-serif";

        let gradient = lineCtx.createLinearGradient(0, 0, 0, 400);
        gradient.addColorStop(0, 'rgba(100, 255, 218, 0.4)');
        gradient.addColorStop(1, 'rgba(100, 255, 218, 0.0)');

        lineChart = new Chart(lineCtx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Avg Anomaly Score',
                    data: scores,
                    borderColor: '#64ffda',
                    backgroundColor: gradient,
                    borderWidth: 2,
                    tension: 0.4,
                    fill: true,
                    pointBackgroundColor: '#0a192f',
                    pointBorderColor: '#64ffda',
                    pointBorderWidth: 2,
                    pointRadius: 4,
                    pointHoverRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { 
                    legend: { display: false },
                    tooltip: {
                        mode: 'index',
                        intersect: false,
                    }
                },
                scales: {
                    x: { grid: { display: false } },
                    y: { 
                        grid: { color: 'rgba(255,255,255,0.05)', drawBorder: false }, 
                        min: 0, 
                        max: 1,
                        ticks: { stepSize: 0.2 }
                    }
                },
                interaction: {
                    mode: 'nearest',
                    axis: 'x',
                    intersect: false
                }
            }
        });

        // Bar Chart
        const severityCounts = { 'NORMAL': 0, 'MINOR': 0, 'MAJOR': 0, 'CRITICAL': 0 };
        records.forEach(r => severityCounts[r.severity]++);

        const barCtx = document.getElementById('barChart').getContext('2d');
        if (barChart) barChart.destroy();

        barChart = new Chart(barCtx, {
            type: 'bar',
            data: {
                labels: ['Normal', 'Minor', 'Major', 'Critical'],
                datasets: [{
                    data: [severityCounts.NORMAL, severityCounts.MINOR, severityCounts.MAJOR, severityCounts.CRITICAL],
                    backgroundColor: [
                        'rgba(100, 255, 218, 0.8)',
                        'rgba(250, 204, 21, 0.8)',
                        'rgba(249, 115, 22, 0.8)',
                        'rgba(239, 68, 68, 0.9)'
                    ],
                    borderRadius: 6,
                    borderSkipped: false,
                    barThickness: 40
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { 
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: (context) => ` ${context.raw} records`
                        }
                    }
                },
                scales: {
                    x: { grid: { display: false } },
                    y: { grid: { color: 'rgba(255,255,255,0.05)' }, beginAtZero: true }
                }
            }
        });
    }

    function renderTable(records, page = 1) {
        const tbody = document.getElementById('logs-table-body');
        tbody.innerHTML = '';
        
        const start = (page - 1) * rowsPerPage;
        const end = start + rowsPerPage;
        const displayRecords = records.slice(start, end);

        displayRecords.forEach(r => {
            const tr = document.createElement('tr');
            tr.className = 'hover:bg-white/5 transition-colors group';
            
            let severityBadge = '';
            if (r.severity === 'CRITICAL') severityBadge = '<span class="inline-flex items-center gap-1.5 px-2.5 py-1 bg-red-500/10 text-red-500 rounded-lg text-xs font-bold border border-red-500/20"><span class="w-1.5 h-1.5 rounded-full bg-red-500 animate-pulse"></span>CRITICAL</span>';
            else if (r.severity === 'MAJOR') severityBadge = '<span class="inline-flex items-center gap-1.5 px-2.5 py-1 bg-orange-500/10 text-orange-400 rounded-lg text-xs font-bold border border-orange-500/20"><span class="w-1.5 h-1.5 rounded-full bg-orange-400"></span>MAJOR</span>';
            else if (r.severity === 'MINOR') severityBadge = '<span class="inline-flex items-center gap-1.5 px-2.5 py-1 bg-yellow-500/10 text-yellow-400 rounded-lg text-xs font-bold border border-yellow-500/20"><span class="w-1.5 h-1.5 rounded-full bg-yellow-400"></span>MINOR</span>';
            else severityBadge = '<span class="inline-flex items-center gap-1.5 px-2.5 py-1 bg-electric-500/10 text-electric-500 rounded-lg text-xs font-bold border border-electric-500/20"><span class="w-1.5 h-1.5 rounded-full bg-electric-500"></span>NORMAL</span>';

            tr.innerHTML = `
                <td class="px-6 py-4 text-gray-400 group-hover:text-gray-300 transition-colors">${r.timestamp}</td>
                <td class="px-6 py-4 font-semibold text-gray-200">${r.chargerId}</td>
                <td class="px-6 py-4 text-gray-300">${r.power}</td>
                <td class="px-6 py-4 text-gray-300">${r.temp}</td>
                <td class="px-6 py-4"><span class="font-mono text-electric-400 bg-electric-500/10 px-2.5 py-1 rounded">${r.score}</span></td>
                <td class="px-6 py-4">${severityBadge}</td>
            `;
            tbody.appendChild(tr);
        });

        document.getElementById('pagination-info').textContent = `Showing ${Math.min(start + 1, records.length)} to ${Math.min(end, records.length)} of ${records.length} entries`;
    }

    function setupPagination(records) {
        const totalPages = Math.ceil(records.length / rowsPerPage);
        const prevBtn = document.getElementById('prev-page');
        const nextBtn = document.getElementById('next-page');
        const numbersContainer = document.getElementById('pagination-numbers');
        
        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled = currentPage === totalPages || totalPages === 0;

        // Simplified numbers logic
        numbersContainer.innerHTML = '';
        
        let startPage = Math.max(1, currentPage - 2);
        let endPage = Math.min(totalPages, startPage + 4);
        if (endPage - startPage < 4) startPage = Math.max(1, endPage - 4);

        for (let i = startPage; i <= endPage; i++) {
            const btn = document.createElement('button');
            btn.textContent = i;
            if (i === currentPage) {
                btn.className = 'px-3.5 py-1.5 bg-electric-500 text-electric-900 font-bold rounded-lg shadow-sm';
            } else {
                btn.className = 'px-3.5 py-1.5 bg-white/5 border border-white/10 text-gray-400 hover:text-white rounded-lg hover:bg-white/10 transition-colors font-medium';
            }
            btn.addEventListener('click', () => {
                currentPage = i;
                renderTable(records, currentPage);
                setupPagination(records);
            });
            numbersContainer.appendChild(btn);
        }

        prevBtn.onclick = () => {
            if (currentPage > 1) {
                currentPage--;
                renderTable(records, currentPage);
                setupPagination(records);
            }
        };

        nextBtn.onclick = () => {
            if (currentPage < totalPages) {
                currentPage++;
                renderTable(records, currentPage);
                setupPagination(records);
            }
        };
    }
    
    // Search functionality
    document.getElementById('table-search').addEventListener('input', (e) => {
        const term = e.target.value.toLowerCase();
        const filtered = currentRecords.filter(r => 
            r.chargerId.toLowerCase().includes(term) || 
            r.severity.toLowerCase().includes(term) ||
            r.timestamp.includes(term)
        );
        currentPage = 1; // Reset page
        renderTable(filtered, currentPage);
        setupPagination(filtered);
    });

    function renderCriticalCards(criticalRecords) {
        const container = document.getElementById('critical-cards-container');
        container.innerHTML = '';

        criticalRecords.forEach((r) => {
            const div = document.createElement('div');
            div.className = 'bg-black/20 border border-red-500/20 rounded-xl p-5 relative overflow-hidden group hover:bg-black/40 hover:border-red-500/40 transition-all cursor-pointer shadow-lg';
            div.innerHTML = `
                <div class="absolute right-0 top-0 bottom-0 w-1 bg-gradient-to-b from-red-500 to-red-600 group-hover:w-1.5 transition-all shadow-[0_0_10px_rgba(239,68,68,0.5)]"></div>
                <!-- Warning Icon BG -->
                <svg class="w-24 h-24 absolute -right-4 -bottom-4 text-red-500/5 group-hover:text-red-500/10 transition-colors transform rotate-12" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"></path></svg>
                
                <div class="flex justify-between items-start mb-4 relative z-10">
                    <div class="flex items-center gap-2">
                        <div class="w-8 h-8 rounded-lg bg-red-500/10 text-red-500 flex items-center justify-center border border-red-500/20">
                            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 10V3L4 14h7v7l9-11h-7z"></path></svg>
                        </div>
                        <h4 class="font-bold text-gray-200">${r.chargerId}</h4>
                    </div>
                    <span class="text-xs font-mono bg-white/5 px-2 py-1 rounded text-red-300 border border-white/5">${r.timestamp.split(' ')[1]}</span>
                </div>
                <div class="space-y-2 text-sm text-gray-400 relative z-10">
                    <div class="flex justify-between items-center bg-white/5 px-3 py-2 rounded">
                        <span>Anomaly Score</span>
                        <span class="text-white font-mono font-bold text-red-400">${r.score}</span>
                    </div>
                    <div class="flex justify-between items-center px-3 py-1">
                        <span>Peak Load</span>
                        <span class="text-white font-medium">${r.power} kW</span>
                    </div>
                    <div class="flex justify-between items-center px-3 py-1">
                        <span>Temperature</span>
                        <span class="text-red-400 font-medium">${r.temp} °C</span>
                    </div>
                </div>
            `;
            container.appendChild(div);
        });
    }

    function animateValue(id, start, end, duration) {
        const obj = document.getElementById(id);
        let startTimestamp = null;
        const step = (timestamp) => {
            if (!startTimestamp) startTimestamp = timestamp;
            const progress = Math.min((timestamp - startTimestamp) / duration, 1);
            obj.innerHTML = Math.floor(progress * (end - start) + start);
            if (progress < 1) {
                window.requestAnimationFrame(step);
            }
        };
        window.requestAnimationFrame(step);
    }
    
    // Download logic
    document.getElementById('download-full-btn').addEventListener('click', async () => {
        if (!selectedFile) {
            alert("No file has been processed yet.");
            return;
        }
        window.open('/api/download-excel/full', '_blank');
    });

    document.getElementById('download-critical-btn').addEventListener('click', async () => {
        if (!selectedFile) {
            alert("No file has been processed yet.");
            return;
        }
        window.open('/api/download-excel/critical', '_blank');
    });
});

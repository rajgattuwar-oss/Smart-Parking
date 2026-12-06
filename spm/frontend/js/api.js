/**
 * SmartPark Unified Frontend API Client & State Helper
 */

const API_BASE = '/api';

const Auth = {
  getToken() {
    return localStorage.getItem('smartpark_token');
  },
  setAuth(token, user) {
    localStorage.setItem('smartpark_token', token);
    localStorage.setItem('smartpark_user', JSON.stringify(user));
  },
  clearAuth() {
    localStorage.removeItem('smartpark_token');
    localStorage.removeItem('smartpark_user');
  },
  getUser() {
    const raw = localStorage.getItem('smartpark_user');
    try {
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  },
  isLoggedIn() {
    return !!this.getToken();
  },
  requireRole(expectedRole) {
    const user = this.getUser();
    if (!user || !this.getToken()) {
      window.location.href = '/login.html';
      return false;
    }
    if (expectedRole && user.role !== expectedRole) {
      if (user.role === 'admin') window.location.href = '/admin/index.html';
      else if (user.role === 'staff') window.location.href = '/staff/index.html';
      else window.location.href = '/customer/index.html';
      return false;
    }
    return true;
  },
  async logout() {
    try {
      await API.post('/auth/logout');
    } catch (e) {
      // ignore
    } finally {
      this.clearAuth();
      window.location.href = '/login.html';
    }
  }
};

const API = {
  async request(endpoint, options = {}) {
    const url = endpoint.startsWith('http') ? endpoint : `${API_BASE}${endpoint}`;
    const headers = options.headers || {};
    
    if (!(options.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
    }

    const token = Auth.getToken();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const config = {
      ...options,
      headers
    };

    try {
      const response = await fetch(url, config);
      const data = await response.json().catch(() => ({}));

      if (response.status === 401) {
        // Token expired or invalid
        Auth.clearAuth();
        if (!window.location.pathname.includes('login.html') && !window.location.pathname.includes('register.html')) {
          showToast('Session expired. Please log in again.', 'error');
          setTimeout(() => { window.location.href = '/login.html'; }, 1200);
        }
        throw new Error(data.message || 'Unauthorized');
      }

      if (!response.ok) {
        const errorMsg = data.errors && data.errors.length ? data.errors.join(', ') : (data.message || 'Request failed');
        throw new Error(errorMsg);
      }

      return data;
    } catch (err) {
      console.error(`API Error [${endpoint}]:`, err);
      throw err;
    }
  },

  get(endpoint, params = {}) {
    const query = new URLSearchParams(params).toString();
    const url = query ? `${endpoint}?${query}` : endpoint;
    return this.request(url, { method: 'GET' });
  },

  post(endpoint, body = {}) {
    return this.request(endpoint, {
      method: 'POST',
      body: JSON.stringify(body)
    });
  },

  put(endpoint, body = {}) {
    return this.request(endpoint, {
      method: 'PUT',
      body: JSON.stringify(body)
    });
  },

  delete(endpoint) {
    return this.request(endpoint, { method: 'DELETE' });
  }
};

// ----------------------------------------------------------------------------
// UI Toast System
// ----------------------------------------------------------------------------
function showToast(message, type = 'info') {
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toast-container';
    container.className = 'toast-container';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `<span>${message}</span>`;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(30px)';
    toast.style.transition = 'all 0.3s ease';
    setTimeout(() => toast.remove(), 300);
  }, 4000);
}

// ----------------------------------------------------------------------------
// Modal Management Helpers
// ----------------------------------------------------------------------------
function openModal(modalId) {
  const modal = document.getElementById(modalId);
  if (modal) {
    modal.classList.add('active');
  }
}

function closeModal(modalId) {
  const modal = document.getElementById(modalId);
  if (modal) {
    modal.classList.remove('active');
  }
}

// ----------------------------------------------------------------------------
// XSS Sanitizer Helper
// ----------------------------------------------------------------------------
function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// ----------------------------------------------------------------------------
// Formatters & Safe Date Parsers
// ----------------------------------------------------------------------------
function parseSafeDate(dateVal) {
  if (!dateVal) return null;
  if (dateVal instanceof Date) {
    return isNaN(dateVal.getTime()) ? null : dateVal;
  }
  let str = String(dateVal).trim();
  // If MySQL datetime "YYYY-MM-DD HH:MM:SS", convert to standard "YYYY-MM-DDTHH:MM:SS"
  if (str.includes(' ') && !str.includes('T') && !str.includes(',')) {
    str = str.replace(' ', 'T');
  }
  const d = new Date(str);
  return isNaN(d.getTime()) ? null : d;
}

function formatCurrency(amount) {
  const num = parseFloat(amount || 0);
  return `₹${num.toFixed(2)}`;
}

function formatDateTime(isoString) {
  const d = parseSafeDate(isoString);
  if (!d) return 'N/A';
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  });
}

function formatDate(isoString) {
  const d = parseSafeDate(isoString);
  if (!d) return 'N/A';
  return d.toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric'
  });
}

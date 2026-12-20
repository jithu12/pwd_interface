/**
 * Accessibility Hub — Main Application JavaScript
 * Progressive enhancement for accessibility features
 */

(function() {
  'use strict';

  // ==========================================================================
  // State
  // ==========================================================================
  const state = {
    textSize: 16,
    highContrast: false,
    visualAlerts: false,
    sidebarOpen: false,
  };

  // ==========================================================================
  // DOM Elements
  // ==========================================================================
  const els = {
    btnTextSmaller: document.getElementById('btn-text-smaller'),
    btnTextReset: document.getElementById('btn-text-reset'),
    btnTextLarger: document.getElementById('btn-text-larger'),
    btnHighContrast: document.getElementById('btn-high-contrast'),
    btnVisualAlerts: document.getElementById('btn-visual-alerts'),
    toastContainer: document.getElementById('toast-container'),
    liveRegion: document.getElementById('live-region'),
    mainContent: document.getElementById('main-content'),
    sidebar: document.getElementById('sidebar'),
    sidebarToggle: document.querySelector('.sidebar-toggle'),
    sidebarBackdrop: document.querySelector('.sidebar-backdrop'),
  };

  // ==========================================================================
  // Text Size Controls
  // ==========================================================================
  function setTextSize(size) {
    state.textSize = Math.min(24, Math.max(13, size));
    document.documentElement.style.setProperty('--font-size-base', state.textSize + 'px');
    announce('Text size set to ' + state.textSize + ' pixels');
    persistTextSize();
  }

  function persistTextSize() {
    try {
      localStorage.setItem('a11y-text-size', state.textSize.toString());
    } catch (e) {
      // Ignore storage errors
    }
  }

  function loadTextSize() {
    try {
      const saved = localStorage.getItem('a11y-text-size');
      if (saved) {
        setTextSize(parseInt(saved, 10));
      }
    } catch (e) {
      // Ignore storage errors
    }
  }

  // ==========================================================================
  // High Contrast Mode
  // ==========================================================================
  function setHighContrast(enabled) {
    state.highContrast = enabled;
    document.documentElement.classList.toggle('hc', enabled);
    if (els.btnHighContrast) {
      els.btnHighContrast.setAttribute('aria-pressed', enabled.toString());
    }
    announce(enabled ? 'High contrast mode enabled' : 'High contrast mode disabled');
    persistHighContrast();
  }

  function persistHighContrast() {
    try {
      localStorage.setItem('a11y-high-contrast', state.highContrast.toString());
    } catch (e) {
      // Ignore storage errors
    }
  }

  function loadHighContrast() {
    try {
      const saved = localStorage.getItem('a11y-high-contrast');
      if (saved === 'true') {
        setHighContrast(true);
      }
    } catch (e) {
      // Ignore storage errors
    }
  }

  // ==========================================================================
  // Visual Alerts (Deaf & HoH — gentle screen-border glow instead of sound)
  // ==========================================================================
  function triggerVisualAlert() {
    if (!state.visualAlerts) return;
    document.body.classList.remove('visual-alert-pulse');
    void document.body.offsetWidth; // restart animation cleanly
    document.body.classList.add('visual-alert-pulse');
    setTimeout(() => document.body.classList.remove('visual-alert-pulse'), 1150);
  }

  function setVisualAlerts(enabled, announceChange = true) {
    state.visualAlerts = enabled;
    if (els.btnVisualAlerts) {
      els.btnVisualAlerts.setAttribute('aria-pressed', enabled.toString());
    }
    try {
      localStorage.setItem('a11y-visual-alerts', enabled.toString());
    } catch (e) {
      // Ignore storage errors
    }
    if (announceChange) {
      announce(enabled ? 'Visual alerts enabled' : 'Visual alerts disabled');
      if (enabled) {
        triggerVisualAlert();
        showToast('Visual alerts enabled — new alerts will show a gentle border glow.', 'info', 2800);
      }
    }
  }

  function loadVisualAlerts() {
    try {
      if (localStorage.getItem('a11y-visual-alerts') === 'true') {
        setVisualAlerts(true, false);
      }
    } catch (e) {
      // Ignore storage errors
    }
  }

  // ==========================================================================
  // Toast Notifications
  // ==========================================================================
  function showToast(message, type = 'success', duration = 5000) {
    if (!els.toastContainer) return;

    const toast = document.createElement('div');
    toast.className = 'toast' + (type !== 'success' ? ' ' + type : '');
    toast.setAttribute('role', 'alert');
    toast.textContent = message;

    els.toastContainer.appendChild(toast);
    triggerVisualAlert();

    // Auto-remove
    setTimeout(() => {
      toast.style.animation = 'slideIn 0.3s ease reverse';
      setTimeout(() => toast.remove(), 300);
    }, duration);
  }

  // ==========================================================================
  // Live Region Announcements
  // ==========================================================================
  function announce(message, priority = 'polite') {
    if (!els.liveRegion) return;
    els.liveRegion.setAttribute('aria-live', priority);
    els.liveRegion.textContent = message;
    // Clear after announcement to allow repeat announcements
    setTimeout(() => { els.liveRegion.textContent = ''; }, 1000);
  }

  // ==========================================================================
  // Copy to Clipboard
  // ==========================================================================
  async function copyToClipboard(text, successMessage = 'Copied to clipboard') {
    try {
      await navigator.clipboard.writeText(text);
      showToast(successMessage, 'success');
      return true;
    } catch (err) {
      // Fallback for older browsers
      const textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      try {
        document.execCommand('copy');
        showToast(successMessage, 'success');
        return true;
      } catch (e) {
        showToast('Failed to copy. Please try manually.', 'error');
        return false;
      } finally {
        textarea.remove();
      }
    }
  }

  // ==========================================================================
  // Form Validation Helpers
  // ==========================================================================
  function validateForm(form) {
    let isValid = true;
    const requiredFields = form.querySelectorAll('[required]');

    requiredFields.forEach(field => {
      const errorId = field.id + '-error';
      let fieldValid = true;

      if (field.type === 'checkbox' && !field.checked) {
        fieldValid = false;
      } else if (field.type === 'radio') {
        const radios = form.querySelectorAll('[name="' + field.name + '"]');
        const checked = Array.from(radios).some(r => r.checked);
        if (!checked) fieldValid = false;
      } else if (!field.value.trim()) {
        fieldValid = false;
      }

      if (!fieldValid) {
        isValid = false;
        field.setAttribute('aria-invalid', 'true');
        if (!document.getElementById(errorId)) {
          const error = document.createElement('span');
          error.id = errorId;
          error.className = 'form-error';
          error.setAttribute('role', 'alert');
          error.textContent = 'This field is required';
          field.parentNode.appendChild(error);
        }
      } else {
        field.setAttribute('aria-invalid', 'false');
        const errorEl = document.getElementById(errorId);
        if (errorEl) errorEl.remove();
      }
    });

    return isValid;
  }

  // ==========================================================================
  // Date Picker Min Date (for 4-day advance notice)
  // ==========================================================================
  function setMinDateForAdvanceNotice(inputId, noticeDays = 4) {
    const input = document.getElementById(inputId);
    if (!input) return;

    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const minDate = new Date(today);
    minDate.setDate(today.getDate() + noticeDays + 1); // +1 because "4 calendar days ahead" means day 5

    const yyyy = minDate.getFullYear();
    const mm = String(minDate.getMonth() + 1).padStart(2, '0');
    const dd = String(minDate.getDate()).padStart(2, '0');
    input.min = `${yyyy}-${mm}-${dd}`;

    // Also add validation on change
    input.addEventListener('change', () => {
      const selected = new Date(input.value);
      if (selected < minDate) {
        input.setCustomValidity('Please select a date at least ' + noticeDays + ' calendar days in advance');
        input.reportValidity();
      } else {
        input.setCustomValidity('');
      }
    });
  }

  // ==========================================================================
  // Confirmation Dialogs
  // ==========================================================================
  function confirmAction(message, onConfirm, onCancel = () => {}) {
    if (confirm(message)) {
      onConfirm();
    } else {
      onCancel();
    }
  }

  // ==========================================================================
  // HTMX Event Helpers
  // ==========================================================================
  function initHtmx() {
    if (typeof htmx === 'undefined') return;

    // Show loading state
    document.body.addEventListener('htmx:beforeRequest', (evt) => {
      const btn = evt.target.closest('button, .btn');
      if (btn) {
        btn.disabled = true;
        btn.dataset.originalText = btn.innerHTML;
        btn.innerHTML = '<span class="spinner" aria-hidden="true"></span> Loading...';
      }
    });

    document.body.addEventListener('htmx:afterRequest', (evt) => {
      const btn = evt.target.closest('button, .btn');
      if (btn && btn.dataset.originalText) {
        btn.disabled = false;
        btn.innerHTML = btn.dataset.originalText;
        delete btn.dataset.originalText;
      }
    });

    // Handle errors
    document.body.addEventListener('htmx:responseError', (evt) => {
      showToast('An error occurred. Please try again.', 'error');
    });
  }

  // ==========================================================================
  // Modals & Collapses (lightweight Bootstrap-compatible handlers)
  // ==========================================================================
  function openModal(modal) {
    if (!modal) return;
    modal.classList.add('show');
    modal.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    const focusable = modal.querySelector('input:not([type="hidden"]), select, textarea, button:not(.btn-close)');
    if (focusable) focusable.focus();
  }

  function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove('show');
    modal.setAttribute('aria-hidden', 'true');
    if (!document.querySelector('.modal.show')) {
      document.body.style.overflow = '';
    }
  }

  function initModalsAndCollapses() {
    document.addEventListener('click', (e) => {
      const opener = e.target.closest('[data-bs-toggle="modal"]');
      if (opener) {
        e.preventDefault();
        const selector = opener.getAttribute('data-bs-target') || opener.getAttribute('href');
        if (selector) openModal(document.querySelector(selector));
        return;
      }

      const dismisser = e.target.closest('[data-bs-dismiss="modal"], [data-modal-close], .modal-close');
      if (dismisser) {
        e.preventDefault();
        closeModal(dismisser.closest('.modal'));
        return;
      }

      if (e.target.classList && e.target.classList.contains('modal') && e.target.classList.contains('show')) {
        closeModal(e.target);
        return;
      }

      const collapseBtn = e.target.closest('[data-toggle="collapse"]');
      if (collapseBtn) {
        e.preventDefault();
        const selector = collapseBtn.getAttribute('data-target');
        const target = selector ? document.querySelector(selector) : null;
        if (target) {
          const isOpen = target.classList.toggle('show');
          collapseBtn.setAttribute('aria-expanded', isOpen.toString());
        }
      }
    });
  }

  // ==========================================================================
  // Keyboard Navigation Enhancements
  // ==========================================================================
  function initKeyboardNav() {
    // Close open modal on Escape
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        const modal = document.querySelector('.modal.show');
        if (modal) {
          closeModal(modal);
        }
      }
    });

    // Arrow key navigation in tab lists
    document.addEventListener('keydown', (e) => {
      const tabs = e.target.closest('.tabs');
      if (!tabs) return;

      const buttons = tabs.querySelectorAll('[role="tab"]');
      const currentIndex = Array.from(buttons).findIndex(btn => btn === e.target);

      if (currentIndex === -1) return;

      let nextIndex = currentIndex;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
        nextIndex = (currentIndex + 1) % buttons.length;
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        nextIndex = (currentIndex - 1 + buttons.length) % buttons.length;
      } else if (e.key === 'Home') {
        nextIndex = 0;
      } else if (e.key === 'End') {
        nextIndex = buttons.length - 1;
      } else {
        return;
      }

      e.preventDefault();
      buttons[nextIndex].focus();
      buttons[nextIndex].click();
    });
  }

  // ==========================================================================
  // Reduced Motion Detection
  // ==========================================================================
  function checkReducedMotion() {
    const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (mediaQuery.matches) {
      document.documentElement.style.setProperty('--transition-fast', '0ms');
      document.documentElement.style.setProperty('--transition-base', '0ms');
      document.documentElement.style.setProperty('--transition-slow', '0ms');
    }
    mediaQuery.addEventListener('change', checkReducedMotion);
  }

  // ==========================================================================
  // Dropdown Toggle (for user menu)
  // ==========================================================================
  function initDropdowns() {
    // User menu dropdown
    document.querySelectorAll('.user-menu-trigger').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        const menu = btn.parentElement.querySelector('.user-menu-dropdown');
        if (menu) {
          const isOpen = !menu.hasAttribute('hidden');
          // Close all other dropdowns
          document.querySelectorAll('.user-menu-dropdown').forEach(m => m.setAttribute('hidden', ''));
          document.querySelectorAll('.user-menu-trigger').forEach(b => b.setAttribute('aria-expanded', 'false'));
          if (!isOpen) {
            menu.removeAttribute('hidden');
            btn.setAttribute('aria-expanded', 'true');
          }
        }
      });
    });

    // Close dropdown on outside click
    document.addEventListener('click', (e) => {
      if (!e.target.closest('.user-menu-trigger')) {
        document.querySelectorAll('.user-menu-dropdown').forEach(m => m.setAttribute('hidden', ''));
        document.querySelectorAll('.user-menu-trigger').forEach(b => b.setAttribute('aria-expanded', 'false'));
      }
    });

    // Close dropdown on Escape
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        document.querySelectorAll('.user-menu-dropdown').forEach(m => m.setAttribute('hidden', ''));
        document.querySelectorAll('.user-menu-trigger').forEach(b => b.setAttribute('aria-expanded', 'false'));
      }
    });
  }

  // ==========================================================================
  // Sidebar Toggle (Mobile)
  // ==========================================================================
  function toggleSidebar() {
    state.sidebarOpen = !state.sidebarOpen;
    if (els.sidebar) {
      els.sidebar.classList.toggle('open', state.sidebarOpen);
      if (window.innerWidth <= 1024) {
        els.sidebar.setAttribute('aria-hidden', (!state.sidebarOpen).toString());
      } else {
        els.sidebar.removeAttribute('aria-hidden');
      }
    }
    if (els.sidebarBackdrop) {
      els.sidebarBackdrop.classList.toggle('show', state.sidebarOpen);
    }
    if (els.sidebarToggle) {
      els.sidebarToggle.setAttribute('aria-expanded', state.sidebarOpen.toString());
    }
  }

  function closeSidebar() {
    state.sidebarOpen = false;
    if (els.sidebar) {
      els.sidebar.classList.remove('open');
      if (window.innerWidth <= 1024) {
        els.sidebar.setAttribute('aria-hidden', 'true');
      } else {
        els.sidebar.removeAttribute('aria-hidden');
      }
    }
    if (els.sidebarBackdrop) {
      els.sidebarBackdrop.classList.remove('show');
    }
    if (els.sidebarToggle) {
      els.sidebarToggle.setAttribute('aria-expanded', 'false');
    }
  }

  // ==========================================================================
  // Initialization
  // ==========================================================================
  function init() {
    // Load persisted settings
    loadTextSize();
    loadHighContrast();
    loadVisualAlerts();

    // Event listeners for accessibility toolbar
    if (els.btnTextSmaller) {
      els.btnTextSmaller.addEventListener('click', () => setTextSize(state.textSize - 2));
    }
    if (els.btnTextReset) {
      els.btnTextReset.addEventListener('click', () => setTextSize(16));
    }
    if (els.btnTextLarger) {
      els.btnTextLarger.addEventListener('click', () => setTextSize(state.textSize + 2));
    }
    if (els.btnHighContrast) {
      els.btnHighContrast.addEventListener('click', () => setHighContrast(!state.highContrast));
    }
    if (els.btnVisualAlerts) {
      els.btnVisualAlerts.addEventListener('click', () => setVisualAlerts(!state.visualAlerts));
    }

    // Global Alt+key navigation shortcuts for Deaf/HoH & keyboard users
    document.addEventListener('keydown', (e) => {
      if (!e.altKey || e.ctrlKey || e.metaKey) return;
      const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      const k = e.key.toLowerCase();
      if (k === 'h') { e.preventDefault(); window.location.href = '/home'; }
      else if (k === 'p') { e.preventDefault(); window.location.href = '/knowledge/phrases'; }
      else if (k === 'n') { e.preventDefault(); window.location.href = '/notifications'; }
      else if (k === 'a') { e.preventDefault(); window.location.href = '/about'; }
    });

    // Sidebar toggle
    if (els.sidebarToggle) {
      els.sidebarToggle.addEventListener('click', toggleSidebar);
    }
    if (els.sidebarBackdrop) {
      els.sidebarBackdrop.addEventListener('click', closeSidebar);
    }
    // Close sidebar when clicking a nav link on mobile
    if (els.sidebar) {
      els.sidebar.querySelectorAll('a').forEach(link => {
        link.addEventListener('click', () => {
          if (window.innerWidth <= 1024) closeSidebar();
        });
      });
    }

    // Initialize modules
    initHtmx();
    initModalsAndCollapses();
    initKeyboardNav();
    checkReducedMotion();
    initDropdowns();

    // Auto-hide flash messages (+ trigger gentle visual alert if enabled)
    const initialToasts = document.querySelectorAll('.flash-messages .toast');
    if (initialToasts.length > 0) {
      triggerVisualAlert();
    }
    initialToasts.forEach(toast => {
      setTimeout(() => {
        toast.style.animation = 'slideIn 0.3s ease reverse';
        setTimeout(() => toast.remove(), 300);
      }, 5000);
    });

    // Expose globals for inline handlers
    window.AccessibilityHub = {
      showToast,
      announce,
      copyToClipboard,
      confirmAction,
      setMinDateForAdvanceNotice,
      validateForm,
    };
  }

  // Run on DOM ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
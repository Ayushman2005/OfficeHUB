import { expect, test } from '@playwright/test';

test.describe('OfficeHub End-to-End Suite', () => {
  test('loads dashboard, opens Ctrl+K palette, runs QR Generator against FastAPI, and checks calculator', async ({ page }) => {
    await page.goto('/dashboard');
    await expect(page.getByText('All-in-One Workspace')).toBeVisible();

    // Open Command Palette via Ctrl+K and jump to QR Code Generator
    await page.keyboard.press('Control+k');
    const searchInput = page.getByPlaceholder('Search tools, actions, or pages...');
    await expect(searchInput).toBeVisible();
    await searchInput.fill('QR Code Generator');
    await page.getByText('QR Code Generator').first().click();

    await expect(page.getByRole('heading', { name: 'QR Code Generator' })).toBeVisible();
    await page.getByRole('button', { name: /Process Now/i }).click();
    await expect(page.getByText('Processing Complete')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('qrcode.png')).toBeVisible();

    // Verify browser-instant Scientific Calculator
    await page.goto('/tools/calculators');
    await expect(page.getByText('= 44')).toBeVisible();
  });

  test('registers user and persists task inside Personal Productivity Workspace', async ({ page }) => {
    const uniq = `e2e_${Date.now()}@example.com`;
    await page.goto('/auth');
    await page.getByRole('button', { name: 'Create an account' }).click();
    await page.getByPlaceholder('Alex Morgan').fill('Playwright QA');
    await page.getByPlaceholder('you@company.com').fill(uniq);
    await page.getByPlaceholder('At least 8 characters').fill('PlaywrightPass123!');
    await page.getByRole('button', { name: 'Create Account' }).click();

    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto('/workspace');
    await page.getByPlaceholder('Add a task or planner item...').fill('Verify E2E persistence');
    await page.getByRole('button', { name: 'Add' }).click();
    await expect(page.getByRole('button', { name: 'Verify E2E persistence' })).toBeVisible();

    await page.reload();
    await expect(page.getByRole('button', { name: 'Verify E2E persistence' })).toBeVisible();
  });

  test('renders cleanly in pure B&W with zero horizontal overflow on 390px mobile and smooth drawer/tabs', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });

    for (const route of ['/dashboard', '/tools', '/tools/qr-generator', '/tools/calculators', '/auth', '/workspace']) {
      await page.goto(route);
      await page.waitForLoadState('networkidle');
      const overflow = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      }));
      expect(overflow.scrollWidth, `Horizontal overflow on ${route}`).toBeLessThanOrEqual(overflow.innerWidth);
    }

    await page.goto('/dashboard');
    const bottomNav = page.getByRole('navigation', { name: 'Mobile quick navigation' });
    await expect(bottomNav).toBeVisible();

    await bottomNav.getByRole('button', { name: 'Menu' }).click();
    await expect(page.getByRole('button', { name: 'Close navigation' })).toBeVisible();
    await page.getByRole('button', { name: 'Close navigation' }).click();
    await expect(page.getByRole('button', { name: 'Close navigation' })).toBeHidden();

    await page.getByRole('button', { name: 'Switch theme' }).click();
    const isDark = await page.evaluate(() => document.documentElement.classList.contains('dark'));
    expect(isDark).toBe(true);
    await page.getByRole('button', { name: 'Switch theme' }).click();
  });
});

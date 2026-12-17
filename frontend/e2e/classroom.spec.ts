import { expect, test } from '@playwright/test';

const localTLS = (baseURL?: string) => Boolean(baseURL && new URL(baseURL).hostname === 'localhost' &&
  process.env.E2E_LOCAL_UNTRUSTED === '1');
const username = process.env.E2E_TEACHER_USERNAME ?? 'teacher';

test.beforeEach(async ({ page }) => { await page.bringToFront(); });

test('lecturer publishes a lecture and sees it in the group history', async ({ page, browser, baseURL }) => {
  const password = process.env.E2E_TEACHER_PASSWORD;
  test.skip(!password, 'Set E2E_TEACHER_PASSWORD for a dedicated test instance');
  const group = `E2E-${Date.now()}`;
  const title = `Лекция ${group}`;
  await page.goto('/teacher');
  await page.getByLabel('Логин преподавателя').fill(username);
  await page.getByLabel('Пароль преподавателя').fill(password!);
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await page.getByRole('button', { name: 'Группы' }).click();
  await page.getByLabel('Список учеников (CSV)').setInputFiles({ name: 'roster.csv', mimeType: 'text/csv',
    buffer: Buffer.from(`group_code,last_name,first_name\n${group},Иванов,Иван\n`) });
  await page.getByRole('button', { name: 'Импортировать список' }).click();
  await expect(page.getByText('Добавлено: 1')).toBeVisible();
  await page.getByRole('button', { name: 'Материалы' }).click();
  await page.getByLabel('Название лекции').fill(title);
  await page.getByLabel('Файл лекции').setInputFiles({ name: 'lecture.html', mimeType: 'text/html',
    buffer: Buffer.from('<h2>Информация и данные</h2><p>Учебный текст.</p>') });
  await page.getByRole('button', { name: 'Загрузить лекцию' }).click();
  await page.getByRole('listitem').filter({ hasText: title }).getByRole('button', { name: 'Опубликовать' }).click();
  await page.getByRole('button', { name: 'Занятия' }).click();
  await page.getByLabel('Группа').selectOption({ label: group });
  const entry = page.getByRole('article').filter({ hasText: title });
  await entry.getByRole('button', { name: 'Начать занятие' }).click();
  const code = await entry.getByTestId('lesson-code').innerText();
  const student = await browser.newPage({ baseURL, ignoreHTTPSErrors: localTLS(baseURL) });
  await student.goto('/');
  await student.getByLabel('Код занятия').fill(code);
  await student.getByLabel('Номер группы').fill(group);
  await student.getByLabel('Фамилия').fill('Иванов');
  await student.getByLabel('Имя', { exact: true }).fill('Иван');
  await student.getByRole('button', { name: 'Войти на занятие' }).click();
  await expect(student.getByRole('heading', { name: 'Информация и данные' })).toBeVisible();
  await student.getByRole('button', { name: 'Ознакомился' }).click();
  await expect(student.getByText('Лекция отмечена как прочитанная')).toBeVisible();
  await page.bringToFront();
  await entry.getByRole('button', { name: 'Завершить занятие' }).click();
  await expect(entry.getByText('Уже проводилось', { exact: true })).toBeVisible();
  await expect(entry.getByText(/Вошли: 1/)).toBeVisible();
  await entry.getByRole('button', { name: 'Провести повторно' }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.getByRole('button', { name: 'Отмена' }).click();
  await expect(entry.getByText('Уже проводилось', { exact: true })).toBeVisible();
  await student.close();
});

test('draft survives closing and the teacher can grade a submitted open answer', async ({ page, browser, baseURL }) => {
  const password = process.env.E2E_TEACHER_PASSWORD;
  test.skip(!password, 'Set E2E_TEACHER_PASSWORD for a dedicated test instance');
  const group = `P-${Date.now()}`;
  const title = `Практическая ${group}`;
  await page.goto('/teacher');
  await page.getByLabel('Логин преподавателя').fill(username);
  await page.getByLabel('Пароль преподавателя').fill(password!);
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Журнал занятий' })).toBeVisible();
  const headers = { Origin: new URL(baseURL!).origin };
  const provision = await page.request.post('/api/teacher/roster/import', { headers, multipart: {
    file: { name: 'group.csv', mimeType: 'text/csv', buffer: Buffer.from(`group_code,last_name,first_name\n${group},Иванов,Иван\n`) },
  } });
  expect(provision.ok()).toBeTruthy();
  await page.getByRole('button', { name: 'Материалы' }).click();
  const practice = { title, instructions: 'Ответьте на **оба** вопроса.', variant_size: 2, tasks: [
    { kind: 'numeric', prompt: 'Сколько будет `1 + 1`?', points: 2, answer: '2', tolerance: '0' },
    { kind: 'open', prompt: 'Поясните <em>вычисление</em>.', points: 3, rubric: '**Объяснение** сложения' },
  ] };
  await page.getByLabel('Файл практической (JSON)').setInputFiles({ name: 'work.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(practice)) });
  await page.getByRole('button', { name: 'Загрузить практическую' }).click();
  await page.getByRole('listitem').filter({ hasText: title }).getByRole('button', { name: 'Опубликовать' }).click();
  await page.getByRole('button', { name: 'Занятия' }).click();
  await page.getByLabel('Группа').selectOption({ label: group });
  const entry = page.getByRole('article').filter({ hasText: title });
  await entry.getByRole('button', { name: 'Начать занятие' }).click();
  const original = await entry.getByTestId('lesson-code').innerText();
  const student = await browser.newPage({ baseURL, ignoreHTTPSErrors: localTLS(baseURL) });
  async function enter(code: string) {
    await student.bringToFront();
    await student.goto('/');
    await student.getByLabel('Код занятия').fill(code);
    await student.getByLabel('Номер группы').fill(group);
    await student.getByLabel('Фамилия').fill('Иванов');
    await student.getByLabel('Имя', { exact: true }).fill('Иван');
    await student.getByRole('button', { name: 'Войти на занятие' }).click();
  }
  await enter(original);
  await expect(student.locator('strong', { hasText: 'оба' })).toBeVisible();
  await expect(student.locator('code', { hasText: '1 + 1' })).toBeVisible();
  await expect(student.locator('em', { hasText: 'вычисление' })).toBeVisible();
  const number = student.getByRole('group', { name: /Задание 1/ }).getByLabel('Ответ');
  const explanation = student.getByRole('group', { name: /Задание 2/ }).getByLabel('Ответ');
  await number.fill('2');
  await explanation.fill('К одному предмету добавляем ещё один.');
  await student.getByRole('button', { name: 'Сохранить черновик' }).click();
  await expect(student.getByText('Черновик сохранён')).toBeVisible();
  await page.bringToFront();
  await entry.getByRole('button', { name: 'Завершить занятие' }).click();
  await entry.getByRole('button', { name: 'Провести повторно' }).click();
  await page.getByRole('button', { name: 'Подтвердить повтор' }).click();
  const repeat = await entry.getByTestId('lesson-code').innerText();
  expect(repeat).not.toEqual(original);
  await enter(repeat);
  await expect(number).toHaveValue('2');
  await expect(explanation).toHaveValue('К одному предмету добавляем ещё один.');
  await page.bringToFront();
  await entry.getByRole('button', { name: 'Результаты занятия' }).click();
  await expect(page.getByRole('cell', { name: 'В процессе' })).toBeVisible();
  await student.bringToFront();
  student.once('dialog', dialog => dialog.accept());
  await student.getByRole('button', { name: 'Сдать работу' }).click();
  await expect(student.getByText('Ожидает проверки')).toBeVisible();
  await page.bringToFront();
  await expect(page.getByRole('cell', { name: /2 \/ 5/ })).toBeVisible();
  await page.getByLabel('Ученик', { exact: true }).fill('Петров');
  await expect(page.getByText('Нет совпадений')).toBeVisible();
  await page.getByRole('button', { name: 'Сбросить фильтры' }).click();
  await expect(page.getByRole('cell', { name: /2 \/ 5/ })).toBeVisible();
  await page.getByRole('button', { name: `${title} / ред. 1` }).click();
  await expect(page.locator('strong', { hasText: 'Объяснение' })).toBeVisible();
  await page.getByRole('spinbutton', { name: /Баллы.*3/ }).fill('3');
  await page.getByRole('button', { name: 'Сохранить оценку' }).click();
  await expect(page.getByRole('cell', { name: '5 / 5' })).toBeVisible();
  await student.bringToFront();
  await student.getByRole('button', { name: 'Изменить ответы' }).click();
  await number.fill('0');
  await explanation.fill('Другой ответ');
  student.once('dialog', dialog => dialog.accept());
  await student.getByRole('button', { name: 'Сдать повторно' }).click();
  await expect(student.getByText('Лучший результат: 5 из 5')).toBeVisible();
  await page.bringToFront();
  await expect(page.getByText('Другой ответ')).toBeVisible();
  await page.getByRole('button', { name: 'Занятия', exact: true }).click();
  await entry.getByRole('button', { name: 'Завершить занятие' }).click();
  await expect(entry.getByText('Уже проводилось', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Статистика' }).click();
  await page.getByLabel('Материал и редакция').selectOption({ label: `${title} / редакция 1` });
  await expect(page.getByRole('cell', { name: 'Ожидает проверки' })).toBeVisible();
  await page.getByRole('spinbutton', { name: /Баллы.*3/ }).fill('3');
  await page.getByRole('button', { name: 'Сохранить оценку' }).click();
  await expect(page.getByRole('cell', { name: /5 \/ 5.*Последняя: 3/ })).toBeVisible();
  await student.close();
});

test('one code opens lecture and practice, and switching keeps unsaved answers', async ({ page, browser, baseURL }) => {
  const password = process.env.E2E_TEACHER_PASSWORD;
  test.skip(!password, 'Set E2E_TEACHER_PASSWORD for a dedicated seeded instance');
  const group = `LOG-${Date.now()}`;
  const origin = new URL(baseURL!).origin;
  const headers = { Origin: origin };
  const signed = await page.request.post('/api/teacher/login', { headers, data: { username, password } });
  expect(signed.ok()).toBeTruthy();
  const roster = await page.request.post('/api/teacher/roster/import', { headers, multipart: {
    file: { name: 'group.csv', mimeType: 'text/csv', buffer: Buffer.from(`group_code,last_name,first_name\n${group},Иванов,Иван\n`) },
  } });
  expect(roster.ok()).toBeTruthy();
  await page.goto('/teacher');
  await page.getByLabel('Группа').selectOption({ label: group });
  const entry = page.getByRole('article').filter({ has: page.getByRole('heading', {
    name: 'Комбинаторика, множества и логика — практика', exact: true,
  }) });
  await expect(entry.getByText('Лекция и практика', { exact: false })).toBeVisible();
  await entry.getByRole('button', { name: 'Начать занятие' }).click();
  const code = await entry.getByTestId('lesson-code').innerText();
  const student = await browser.newPage({ baseURL, ignoreHTTPSErrors: localTLS(baseURL) });
  await student.goto('/');
  await student.getByLabel('Код занятия').fill(code);
  await student.getByLabel('Номер группы').fill(group);
  await student.getByLabel('Фамилия').fill('Иванов');
  await student.getByLabel('Имя', { exact: true }).fill('Иван');
  await student.getByRole('button', { name: 'Войти на занятие' }).click();
  await expect(student.getByRole('heading', { name: 'Чему научимся' })).toBeVisible();
  const explanation = student.getByText('По закону де Моргана:', { exact: false });
  const toggle = student.getByText('Как упростить НЕ(A И B)?', { exact: true });
  await expect(toggle).toBeVisible();
  await expect(explanation).toBeHidden();
  await toggle.click();
  await expect(explanation).toBeVisible();
  await toggle.click();
  await expect(explanation).toBeHidden();
  await student.getByRole('button', { name: 'Ознакомился' }).click();
  await expect(student.getByText('Лекция отмечена как прочитанная')).toBeVisible();
  await student.getByRole('button', { name: 'Перейти к практике' }).click();
  await expect(student.getByRole('group', { name: /Задание [1-6]/ })).toHaveCount(6);
  const answer = student.getByRole('group', { name: /Задание 1/ }).getByLabel('Ответ');
  await answer.fill('Черновик без сохранения');
  await student.getByRole('button', { name: 'Лекция', exact: true }).click();
  await expect(toggle).toBeVisible();
  await expect(student.getByText('Лекция отмечена как прочитанная')).toBeVisible();
  await student.getByRole('button', { name: 'Практика', exact: true }).click();
  await expect(answer).toHaveValue('Черновик без сохранения');
  await student.getByRole('button', { name: 'Выйти' }).click();
  await expect(student.getByLabel('Код занятия')).toBeVisible();
  await student.close();
});

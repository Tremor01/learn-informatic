import { Student } from './student/Student';
import { Teacher } from './teacher/Teacher';

export function App() {
  const teacher = location.pathname.startsWith('/teacher');
  return <>
    <header className="top"><a className="brand" href="/">Учебный класс<span>Информатика</span></a>
      <a className="secondary-link" href={teacher ? '/' : '/teacher'}>{teacher ? 'Экран ученика' : 'Преподавателю'}</a>
    </header>
    <main className={teacher ? 'wide' : 'study'}>{teacher ? <Teacher /> : <Student />}</main>
  </>;
}

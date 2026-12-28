"""Create an isolated instrumented source tree. No edits to the real solver."""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'build' / ('prof-row-src' if '--row' in sys.argv else 'prof-src')
SRC = 'Fortran-ComputingCore'
OUT.mkdir(exist_ok=True, parents=True)
shutil.copytree(ROOT / SRC, OUT / SRC, dirs_exist_ok=True)
shutil.copytree(ROOT / 'tests' / 'fortran', OUT / 'tests' / 'fortran', dirs_exist_ok=True)
shutil.copy2(ROOT / 'CMakeLists.txt', OUT)
shutil.copy2(HERE / 'timers.c', OUT)


def edit(file, *changes):
    path = OUT / (file if file.endswith('.txt') else SRC + '/' + file + '.f90')
    s = path.read_text(encoding='utf8')
    for old, new in changes:
        if s.count(old) != 1:
            raise ValueError(f'Check instrumentation at {file}: {old}')
        s = s.replace(old, new)
    path.write_text(s, encoding='utf8', newline='\n')


def timed(index, expr):
    return expr, f'call timer_begin({index})\n    {expr}\n    call timer_end({index})'


timers = """
  interface
    subroutine timer_begin(i) bind(C)
      use iso_c_binding
      integer(c_int), value :: i
    end subroutine
    subroutine timer_end(i) bind(C)
      use iso_c_binding
      integer(c_int), value :: i
    end subroutine
    subroutine profile_print() bind(C)
    end subroutine
  end interface
"""
edit('CMakeLists.txt', ('add_library(hydroiso_cvode STATIC',
                        'add_library(hydroiso_cvode STATIC timers.c'),
     ('  target_link_libraries(test_core PRIVATE hydroiso_core)',
      '  target_link_libraries(test_core PRIVATE hydroiso_cvode)'))
edit('numerics/cvode_backend', ('  public :: cvode_solver, create_cvode_solver', """
  public :: cvode_solver, create_cvode_solver
  interface
    function profile_attach(ls, mat, fn) result(wrapped) bind(C)
      import c_ptr, c_funptr
      type(c_ptr), value :: ls, mat
      type(c_funptr), value :: fn
      type(c_funptr) :: wrapped
    end function
    subroutine profile_check(mem) bind(C)
      import c_ptr
      type(c_ptr), value :: mem
    end subroutine
  end interface"""),
     ('    solver%memory = FCVodeCreate', '''    rhs = profile_attach(c_loc(solver%linear_solver), c_loc(solver%matrix), rhs)
    solver%memory = FCVodeCreate'''),
     ('    stats = solver_stats()', '    call profile_check(self%memory)\n    stats = solver_stats()'))
edit('main', ('  implicit none', '  implicit none\n'+timers),
     ('  call parse_arguments(', '  call timer_begin(0)\n  call parse_arguments('),
     timed(1, 'call solver%advance(target_time, current_time)'),
     ('    real(dp) :: consumed', '    real(dp) :: consumed\n    call timer_begin(2)'),
     ('  end subroutine write_current_snapshot', '    call timer_end(2)\n  end subroutine write_current_snapshot'),
     ('  subroutine calculate_observables()\n', '  subroutine calculate_observables()\n    call timer_begin(4)\n'),
     ('  end subroutine calculate_observables', '    call timer_end(4)\n  end subroutine calculate_observables'),
     ("  write(*,'(a,i0)') 'CVODE steps: '", """  call timer_end(0)
  call profile_print()
  write(*,'(a,i0)') 'CVODE steps: '"""))
edit('io/output', ('  private\n', '  private\n'+timers),
     ('    do j = 1, mesh%n', '    call timer_begin(3)\n    do j = 1, mesh%n'),
     ("    write(files%averages,'(es24.16e3)',advance='no') time",
      "    call timer_end(3)\n    write(files%averages,'(es24.16e3)',advance='no') time"))
if '--row' in sys.argv:
    edit('io/output', ("""      write(files%profiles,'(es24.16e3,a,i0,a,es24.16e3)',advance='no') time, ',', j, ',', mesh%center(j)
      do i = 1, ns
        write(files%profiles,'(a,es24.16e3)',advance='no') ',', c_flat(k+i)
      end do
      write(files%profiles,*)""",
    """      write(files%profiles,'(es24.16e3,a,i0,a,es24.16e3,15(",",es24.16e3))') &
        time, ',', j, ',', mesh%center(j), c_flat(k+1:k+ns)"""))

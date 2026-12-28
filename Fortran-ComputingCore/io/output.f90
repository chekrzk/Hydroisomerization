module output_io
  use kinds, only: dp
  use, intrinsic :: ieee_arithmetic, only: ieee_value, ieee_quiet_nan
  use species, only: ns, species_names
  use fvm_1d, only: radial_mesh
  use model_types, only: solver_stats
  implicit none
  private
  public :: output_files, open_outputs, write_snapshot, write_statistics, write_diffusivities, close_outputs

  public :: open_film_outputs, write_film_snapshot
  public :: write_constants, write_diagnostics

  type :: output_files
    integer :: profiles = -1
    integer :: averages = -1
    integer :: rates = -1
    integer :: fluxes = -1
    integer :: sources = -1
    integer :: balances = -1, performance = -1
    integer :: surface = -1, drop = -1, overall = -1
  end type output_files
contains
  subroutine open_outputs(directory, files)
    character(len=*), intent(in) :: directory
    type(output_files), intent(out) :: files
    integer :: i
    open(newunit=files%profiles, file=trim(directory)//'/profiles.csv', status='replace', action='write')
    open(newunit=files%averages, file=trim(directory)//'/averages.csv', status='replace', action='write')
    open(newunit=files%rates, file=trim(directory)//'/reaction_rates.csv', status='replace', action='write')
    open(newunit=files%fluxes, file=trim(directory)//'/surface_fluxes.csv', status='replace', action='write')
    open(newunit=files%sources, file=trim(directory)//'/average_sources.csv', status='replace', action='write')
    open(newunit=files%balances, file=trim(directory)//'/balance_residuals.csv', status='replace', action='write')
    open(newunit=files%performance, file=trim(directory)//'/performance.csv', status='replace', action='write')
    write(files%performance,'(a)') 'time_s,c16_consumption_mol_m3_s,c16_consumed_mol_m3,'// &
        'isomer_flux_mol_m2_s,integration_method'
    write(files%profiles,'(a)',advance='no') 'time_s,cell,r_m'

    write(files%averages,'(a)',advance='no') 'time_s'
    write(files%rates,'(a)',advance='no') 'time_s'
    write(files%fluxes,'(a)',advance='no') 'time_s'
    write(files%sources,'(a)',advance='no') 'time_s'
    write(files%balances,'(a)',advance='no') 'time_s'
    do i = 1, ns
      write(files%profiles,'(a)',advance='no') ','//trim(species_names(i))
      write(files%averages,'(a)',advance='no') ','//trim(species_names(i))
      write(files%rates,'(a,i0)',advance='no') ',R',i
      write(files%rates,'(a,i0)',advance='no') ',eta_R',i
      write(files%fluxes,'(a)',advance='no') ','//trim(species_names(i))
      write(files%sources,'(a)',advance='no') ','//trim(species_names(i))
      write(files%balances,'(a)',advance='no') ','//trim(species_names(i))
    end do
    write(files%profiles,*)
    write(files%averages,*)
    write(files%rates,*)
    write(files%fluxes,*)
    write(files%sources,*)
    write(files%balances,*)
  end subroutine open_outputs

  subroutine open_film_outputs(directory,files,km,bi,bulk)
    character(*), intent(in) :: directory
    type(output_files), intent(inout) :: files
    real(dp), intent(in) :: km(ns), bi(ns), bulk(ns)
    integer :: i, unit
    open(newunit=unit,file=trim(directory)//'/external_transfer.csv',status='replace',action='write')
    write(unit,'(a)') 'species,km_m_s,Bi_m,bulk_mol_m3'
    open(newunit=files%surface,file=trim(directory)//'/surface_concentrations.csv',status='replace',action='write')
    open(newunit=files%drop,file=trim(directory)//'/film_drop.csv',status='replace',action='write')
    open(newunit=files%overall,file=trim(directory)//'/overall_effectiveness.csv',status='replace',action='write')
    write(files%surface,'(a)',advance='no') 'time_s'
    write(files%drop,'(a)',advance='no') 'time_s'
    write(files%overall,'(a)',advance='no') 'time_s'
    do i=1,ns
      write(unit,'(a,3(",",es24.16e3))') trim(species_names(i)),km(i),bi(i),bulk(i)
      write(files%surface,'(a)',advance='no') ','//trim(species_names(i))
      write(files%drop,'(a)',advance='no') ','//trim(species_names(i))
      write(files%overall,'(a,i0)',advance='no') ',R',i
    end do
    close(unit)
    write(files%surface,*)
    write(files%drop,*)
    write(files%overall,*)
  end subroutine

  subroutine write_film_snapshot(files,time,surface,drop,avg_rates,bulk_rates)
    type(output_files), intent(in) :: files
    real(dp), intent(in) :: time,surface(ns),drop(ns),avg_rates(ns),bulk_rates(ns)
    real(dp) :: overall(ns)
    integer :: i
    do i=1,ns
      overall(i)=rate_ratio(avg_rates(i),bulk_rates(i))
    end do
    write(files%surface,'(*(es24.16e3,:,","))') time,surface
    write(files%drop,'(*(es24.16e3,:,","))') time,drop
    write(files%overall,'(*(es24.16e3,:,","))') time,overall
  end subroutine

  pure real(dp) function rate_ratio(avg,ref) result(eta)
    real(dp), intent(in) :: avg,ref
    eta = ieee_value(0.0_dp, ieee_quiet_nan)
    if (abs(ref)>max(tiny(1.0_dp),epsilon(1.0_dp)*abs(avg))) eta = avg/ref
  end function

  subroutine write_snapshot(files, time, mesh, c_flat, average, avg_rates, surface_rates, flux, sources, residuals, consumed)
    type(output_files), intent(in) :: files
    real(dp), intent(in) :: time, c_flat(:), average(ns), avg_rates(ns), surface_rates(ns), flux(ns)
    real(dp), intent(in) :: sources(ns), residuals(ns), consumed
    type(radial_mesh), intent(in) :: mesh
    real(dp) :: eta
    integer :: i, j, k
    ! C2 and C3 are the two stable C16 isomer groups. Positive flux leaves the pellet.
    write(files%performance,'(es24.16e3,3(",",es24.16e3),a)') time,-sources(1),consumed,flux(2)+flux(3),',cvode'
    do j = 1, mesh%n
      k = (j-1)*ns
      write(files%profiles,'(es24.16e3,a,i0,a,es24.16e3)',advance='no') time, ',', j, ',', mesh%center(j)
      do i = 1, ns
        write(files%profiles,'(a,es24.16e3)',advance='no') ',', c_flat(k+i)
      end do
      write(files%profiles,*)
    end do
    write(files%averages,'(es24.16e3)',advance='no') time
    write(files%rates,'(es24.16e3)',advance='no') time
    write(files%fluxes,'(es24.16e3)',advance='no') time
    write(files%sources,'(es24.16e3)',advance='no') time
    write(files%balances,'(es24.16e3)',advance='no') time
    do i = 1, ns
      write(files%averages,'(a,es24.16e3)',advance='no') ',', average(i)
      if (files%surface /= -1) then
        eta = rate_ratio(avg_rates(i),surface_rates(i))
      else if (abs(surface_rates(i)) > tiny(1.0_dp)) then
        eta = avg_rates(i)/surface_rates(i)
      else
        eta = ieee_value(0.0_dp, ieee_quiet_nan)
      end if
      write(files%rates,'(a,es24.16e3,a,es24.16e3)',advance='no') ',', avg_rates(i), ',', eta
      write(files%fluxes,'(a,es24.16e3)',advance='no') ',', flux(i)
      write(files%sources,'(a,es24.16e3)',advance='no') ',', sources(i)
      write(files%balances,'(a,es24.16e3)',advance='no') ',', residuals(i)
    end do
    write(files%averages,*)
    write(files%rates,*)
    write(files%fluxes,*)
    write(files%sources,*)
    write(files%balances,*)
  end subroutine write_snapshot

  subroutine write_statistics(directory, stats, min_concentration)
    character(len=*), intent(in) :: directory
    type(solver_stats), intent(in) :: stats
    real(dp), intent(in) :: min_concentration
    integer :: unit
    open(newunit=unit, file=trim(directory)//'/solver_statistics.csv', status='replace', action='write')
    write(unit,'(a)') 'metric,value'
    write(unit,'(a,i0)') 'steps,', stats%steps
    write(unit,'(a,i0)') 'rhs_evaluations,', stats%rhs_evaluations
    write(unit,'(a,i0)') 'error_test_failures,', stats%error_test_failures
    write(unit,'(a,i0)') 'nonlinear_iterations,', stats%nonlinear_iterations
    write(unit,'(a,i0)') 'nonlinear_failures,', stats%nonlinear_failures
    write(unit,'(a,es24.16e3)') 'minimum_concentration,', min_concentration
    close(unit)
  end subroutine write_statistics

  subroutine write_diffusivities(directory, diffusivity)
    character(len=*), intent(in) :: directory
    real(dp), intent(in) :: diffusivity(ns)
    integer :: unit, i
    open(newunit=unit, file=trim(directory)//'/effective_diffusivities.csv', &
         status='replace', action='write')
    write(unit,'(a)') 'species,effective_diffusivity_m2_s'
    do i = 1, ns
      write(unit,'(a,a,es24.16e3)') trim(species_names(i)), ',', diffusivity(i)
    end do
    close(unit)
  end subroutine write_diffusivities

  subroutine close_outputs(files)
    type(output_files), intent(inout) :: files
    if (files%profiles /= -1) close(files%profiles)
    if (files%averages /= -1) close(files%averages)
    if (files%rates /= -1) close(files%rates)
    if (files%fluxes /= -1) close(files%fluxes)
    if (files%sources /= -1) close(files%sources)
    if (files%balances /= -1) close(files%balances)
    if (files%performance /= -1) close(files%performance)
    if (files%surface /= -1) close(files%surface)
    if (files%drop /= -1) close(files%drop)
    if (files%overall /= -1) close(files%overall)
  end subroutine close_outputs
  subroutine write_constants(p)
    use kinetics, only: kinetic_parameters
    type(kinetic_parameters), intent(in) :: p
    integer :: j
    write(*,'(a)') 'reaction,k_forward_per_min,k_reverse_per_min'
    do j=1,ns
      write(*,'(i0,2(",",es24.16e3))') j,p%k_forward(j),p%k_reverse(j)
    end do
  end subroutine

  subroutine write_diagnostics(directory)
    use effectiveness, only: cylindrical_first_order_fvm_eta, cylindrical_effectiveness
    character(*), intent(in) :: directory
    integer :: unit, j
    real(dp) :: phi, analytical, numerical
    open(newunit=unit, file=directory//'/thiele_diagnostic.csv', status='replace', action='write')
    write(unit,'(a)') 'phi,eta_analytical,eta_fvm_200,relative_error'
    do j=0,79
      phi=10.0_dp**(-3.0_dp+5.0_dp*j/79.0_dp)
      analytical=cylindrical_effectiveness(phi)
      numerical=cylindrical_first_order_fvm_eta(phi,200)
      write(unit,'(es24.16e3,3(",",es24.16e3))') phi,analytical,numerical,abs(numerical-analytical)/analytical
    end do
    close(unit)
  end subroutine
end module output_io

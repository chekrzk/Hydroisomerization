! Independent CPU microbenchmark. Run after a V2.1 band simulation (two snapshots).
program kernels
  use kinds, only: dp, i8
  use species, only: ns
  use kinetics, only: kinetic_parameters, initialize_kinetics, species_sources, reaction_rates
  use pellet_1d, only: initialize_pellet_model, pellet_rhs
  use config_io, only: read_simulation_config
  use model_types, only: simulation_config
  use liquid_diffusion, only: effective_liquid_diffusivity
  use stoichiometry, only: build_stoichiometric_matrix
  implicit none
  type(simulation_config) :: cfg
  type(kinetic_parameters) :: p
  integer :: cell, n, j, k, trial, mode, rep, step, repeats, unit
  real(dp) :: radius, t, deff(ns), nu(ns,ns), rates(ns), value
  real(dp), allocatable :: state(:), work(:), full(:), diff(:)
  integer(i8) :: start, finish, hz
  character(1024) :: path
  character(16), parameter :: names(5) = [character(16) :: 'full', 'diffusion', 'sources', 'rates', 'cached_nu']

  call get_command_argument(1,path)
  call read_simulation_config(trim(path), cfg)
  call get_command_argument(2,path)
  read(path,*) n
  cfg%nr = n
  allocate(state(n*ns), work(n*ns), full(n*ns), diff(n*ns))
  open(newunit=unit, file='profiles.csv', status='old', action='read')
  do j=1,n+1
    read(unit,*)
  end do
  do j=1,n
    read(unit,*) t,cell,radius,state((j-1)*ns+1:j*ns)
    if (cell /= j .or. abs(t-cfg%t_end)>1.0e-8_dp) error stop 'Expected final profile'
  end do
  close(unit)
  p = initialize_kinetics(cfg%temperature, cfg%ln_k0_forward, cfg%activation_forward, &
    cfg%ln_k0_reverse, cfg%activation_reverse, cfg%reversible, cfg%acid_activity, cfg%concentration_reference)
  deff = effective_liquid_diffusivity(cfg%bulk_diffusivity_reference, cfg%diffusivity_reference_temperature, &
    cfg%solvent_viscosity_reference, cfg%temperature, cfg%solvent_viscosity, cfg%porosity, cfg%tortuosity)
  nu = build_stoichiometric_matrix()
  repeats = max(64, 500000/n)
  do trial = 1,5
    do step = 1,5
      mode = 1+mod(step+trial-2,5)
      call initialize_pellet_model(n, cfg%radius, deff, cfg%c_bulk, p, enable_reaction=(mode/=2), film_km=cfg%km)
      call system_clock(start,hz)
      do rep = 1,repeats
        select case(mode)
        case(1,2)
          call pellet_rhs(state,work)
        case(3)
          do k=1,n*ns,ns
            call species_sources(state(k:k+ns-1),p,work(k:k+ns-1))
          end do
        case(4)
          do k=1,n*ns,ns
            call reaction_rates(state(k:k+ns-1),p,work(k:k+ns-1))
          end do
        case(5)
          do k=1,n*ns,ns
            call reaction_rates(state(k:k+ns-1),p,rates)
            work(k:k+ns-1)=matmul(nu,rates)
          end do
        end select
      end do
      call system_clock(finish)
      if (mode==1) full=work
      if (mode==2) diff=work
      value = 1e6_dp*real(finish-start,dp)/real(hz,dp)/repeats
      write(*,'(i0,",",i0,",",a,",",f12.6,",",es24.16e3)') n,trial,trim(names(mode)),value,sum(abs(work))
    end do
    ! Last timed mode may not be the kinetics loop.
    do k=1,n*ns,ns
      call species_sources(state(k:k+ns-1),p,work(k:k+ns-1))
      call reaction_rates(state(k:k+ns-1),p,rates)
      if (maxval(abs(work(k:k+ns-1)-matmul(nu,rates)))>1.0e-12_dp) error stop 'stoichiometry mismatch'
    end do
    if (maxval(abs(full-(diff+work)))>1.0e-12_dp) error stop 'RHS mismatch'
  end do
end program kernels
